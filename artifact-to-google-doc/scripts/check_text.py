# /// script
# requires-python = ">=3.11"
# dependencies = ["beautifulsoup4"]
# ///
"""The gate before any upload: the converted page holds the artifact's visible text, whole and in order.

Compares the two texts without white space.
Left out on the artifact's side, always: scripts, styles, the words inside SVG drawings (they are in the picture;
put the drawing's description in the picture's alt text) and text for screen readers only (.vh, .sr-only,
.visually-hidden). --skip adds selectors to that list: interactive controls (a Print button) and other
screen-reader classes, nothing else. What each added selector removed is printed.
Left out on the converted side: text marked class="gen" (written out because the artifact draws it with CSS);
it is listed so you can see what was added.
Also checks that every link is there with the same address, and that every link inside the page has its bookmark.

Usage: uv run check_text.py <artifact.html> <converted.html> [--root "main"] [--skip "button.print,.tabs"]
       --root: CSS selector of the artifact's content. When it matches several elements, all are compared, in order.
Exit code 0 when everything matches, 1 otherwise, 2 when --root matches nothing.
"""
import argparse
import difflib
import re
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup, Tag

ALWAYS = "script,style,template,noscript,svg,.vh,.sr-only,.visually-hidden"


def squeeze(text: str) -> str:
    """The text without white space and zero-width characters: the form in which every export is compared."""
    return "".join(ch for ch in text if not ch.isspace() and ch not in "​﻿")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("artifact", type=Path)
    ap.add_argument("converted", type=Path)
    ap.add_argument("--root", default="body", help="CSS selector of the artifact's content")
    ap.add_argument("--skip", default="", help="more CSS selectors to leave out on the artifact's side")
    args = ap.parse_args()
    soup = BeautifulSoup(args.artifact.read_text(encoding="utf-8"), "html.parser")
    found = soup.select(args.root)
    if not found:
        print(f"--root {args.root!r} matches nothing in the artifact")
        raise SystemExit(2)
    roots: list[Tag] = [el for el in found if not any(parent in found for parent in el.parents)]
    if len(roots) > 1:
        print(f"--root {args.root!r} matches {len(roots)} elements: all are compared, in page order")
    out = BeautifulSoup(args.converted.read_text(encoding="utf-8"), "html.parser").body
    for root in roots:
        for el in root.select(ALWAYS):
            el.decompose()
    for selector in [s.strip() for s in args.skip.split(",") if s.strip()]:
        gone = [el for root in roots for el in root.select(selector)]
        words = " | ".join(" ".join(el.get_text(" ", strip=True).split())[:40] for el in gone[:5])
        words += f" | and {len(gone) - 5} more" if len(gone) > 5 else ""
        print(f"left out by --skip {selector!r}: {len(gone)} elements, "
              f"{sum(len(squeeze(el.get_text())) for el in gone)} characters ({words})")
        for el in gone:
            el.decompose()
    written = [g.get_text() for g in out.select(".gen")]
    for el in out.select(".gen"):
        el.decompose()

    ok = True
    a, b = squeeze("".join(root.get_text() for root in roots)), squeeze(out.get_text())
    print(f"artifact text: {len(a)} characters without spaces; converted: {len(b)}")
    if a == b:
        print("TEXT: identical, same order")
    else:
        ok = False
        print("TEXT: DIFFERENT")
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if tag != "equal":
                print(f"  {tag}: artifact {a[i1:i2][:90]!r} converted {b[j1:j2][:90]!r} (after {a[max(0, i1 - 40):i1]!r})")
    print("written out for CSS-drawn text:", dict(Counter(written)) or "nothing")

    src_links = Counter(x["href"] for root in roots for x in root.find_all("a", href=True))
    out_links = Counter(x["href"] for x in out.find_all("a", href=True))
    same = src_links == out_links
    ok &= same
    print(f"links equal: {same} ({sum(src_links.values())} in the artifact, {sum(out_links.values())} converted)")
    if not same:
        print("  missing:", dict(src_links - out_links), "extra:", dict(out_links - src_links))
    ids = [x["id"] for x in out.find_all(id=True)]
    dangling = sorted({h for h in out_links if h.startswith("#") and h[1:] not in ids})
    twice = sorted({i for i in ids if ids.count(i) > 1 and "#" + i in out_links})
    ok &= not dangling and not twice
    print("links inside the page without a bookmark:", dangling or "none")
    if twice:
        print("bookmarks written twice:", twice)
    print("pictures:", len(out.find_all("img")), "tables:", len(out.find_all("table")),
          "headings:", dict(sorted(Counter(h.name for h in out.find_all(re.compile(r"^h[1-6]$"))).items())))
    tall = [i for i in out.find_all("img") if float((re.search(r"height:([\d.]+)pt", i.get("style", "")) or [0, "0"])[1]) > 20]
    no_alt = sum(1 for i in tall if not i.get("alt"))
    if no_alt:
        print(f"note: {no_alt} of {len(tall)} large pictures have no description (alt text)")
    print("RESULT:", "pass" if ok else "FAIL")
    raise SystemExit(0 if ok else 1)


main()
