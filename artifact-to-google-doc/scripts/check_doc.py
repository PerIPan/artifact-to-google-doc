# /// script
# requires-python = ">=3.11"
# dependencies = ["beautifulsoup4"]
# ///
"""Compare the Google Doc (its HTML export) with the page it was made from: text, links, bookmarks, pictures, tables.

Usage: uv run check_doc.py <converted.html> <the Doc's HTML export>
Run it on the final Doc. A Doc made straight from HTML shows every link inside the document "without a target":
Google's import of HTML writes no bookmark targets. The Word-file round (docx_patch.py) is what makes them real.
Exit code 0 when everything matches, 1 otherwise.
"""
import argparse
import difflib
import re
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup, Tag

HEADING = re.compile(r"^h[1-6]$")


def squeeze(text: str) -> str:
    """The text without white space and zero-width characters: the form in which every export is compared."""
    return "".join(ch for ch in text if not ch.isspace() and ch not in "​﻿")


def outside(href: str) -> str:
    """Google wraps outside links as google.com/url?q=<address>: unwrap."""
    if href.startswith("https://www.google.com/url"):
        return parse_qs(urlparse(href).query).get("q", [href])[0]
    return href


def links(body: Tag, inside: bool) -> list[Tag]:
    return [a for a in body.find_all("a", href=True) if a["href"].startswith("#") == inside]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("converted", type=Path)
    ap.add_argument("export", type=Path)
    args = ap.parse_args()
    up = BeautifulSoup(args.converted.read_text(encoding="utf-8"), "html.parser").body
    got = BeautifulSoup(args.export.read_text(encoding="utf-8"), "html.parser").body

    a, b = squeeze(up.get_text()), squeeze(got.get_text())
    ok = a == b
    print(f"uploaded text: {len(a)} characters without spaces; Google Doc: {len(b)}")
    if ok:
        print("TEXT: identical, same order")
    else:
        print("TEXT: DIFFERENT")
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if tag != "equal":
                print(f"  {tag}: uploaded {a[i1:i2][:80]!r} Doc {b[j1:j2][:80]!r} (after {a[max(0, i1 - 40):i1]!r})")

    up_out = Counter(x["href"] for x in links(up, inside=False))
    got_out = Counter(outside(x["href"]) for x in links(got, inside=False))
    ok &= up_out == got_out
    print(f"outside links equal: {up_out == got_out} ({sum(up_out.values())} uploaded, {sum(got_out.values())} in the Doc)")
    if up_out != got_out:
        print("  missing:", list((up_out - got_out).items())[:6], "extra:", list((got_out - up_out).items())[:6])

    up_in, got_in = links(up, inside=True), links(got, inside=True)
    marks = {x.get("id") for x in got.find_all(id=True)} | {x.get("name") for x in got.find_all("a", attrs={"name": True})}
    lost = sorted({x["href"] for x in got_in if x["href"][1:] not in marks})
    ok &= len(up_in) == len(got_in) and not lost
    print(f"links inside the document: {len(up_in)} uploaded, {len(got_in)} in the Doc; without a target: {lost or 'none'}")
    # Google renames the bookmarks, so compare what reaches each one: the same link texts, in both
    by_up: dict[str, list[str]] = {}
    by_got: dict[str, list[str]] = {}
    for x in up_in:
        by_up.setdefault(x["href"], []).append(squeeze(x.get_text()))
    for x in got_in:
        by_got.setdefault(x["href"], []).append(squeeze(x.get_text()))
    same = sorted(map(tuple, by_up.values())) == sorted(map(tuple, by_got.values()))
    ok &= same
    print(f"distinct bookmarks linked: {len(by_up)} uploaded, {len(by_got)} in the Doc; link texts per bookmark equal: {same}")

    for what, tag in (("pictures", "img"), ("tables", "table"), ("list entries", "li")):
        n_up, n_got = len(up.find_all(tag)), len(got.find_all(tag))
        ok &= n_up == n_got
        print(f"{what}: {n_up} uploaded, {n_got} in the Doc")
    h_up, h_got = (dict(sorted(Counter(h.name for h in body.find_all(HEADING)).items())) for body in (up, got))
    ok &= h_up == h_got
    print(f"headings: {h_up} uploaded, {h_got} in the Doc")
    print("RESULT:", "pass" if ok else "FAIL")
    raise SystemExit(0 if ok else 1)


main()
