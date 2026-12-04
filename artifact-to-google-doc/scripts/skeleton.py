# /// script
# requires-python = ">=3.11"
# dependencies = ["beautifulsoup4"]
# ///
"""Print an artifact's element tree, compactly: one line per block, with its classes, id and first words.

Read this before writing the converter: every tag.class that appears here needs a rule.
Usage: uv run skeleton.py <artifact.html> [--root "main"] [--words 60]
       --root: CSS selector of the content. When it matches several elements, all are printed, in page order.
"""
import argparse
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup, Tag

INLINE = {"a", "b", "strong", "em", "i", "span", "sup", "sub", "small", "code", "kbd", "samp", "br", "u", "s", "del", "ins",
          "mark", "abbr", "time", "cite", "q", "var", "label"}


def roots_of(soup: BeautifulSoup, selector: str) -> list[Tag]:
    """The elements the selector matches, without those that sit inside another match."""
    found = soup.select(selector)
    if not found:
        raise SystemExit(f"--root {selector!r} matches nothing in the artifact")
    return [el for el in found if not any(parent in found for parent in el.parents)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("artifact", type=Path)
    ap.add_argument("--root", default="body")
    ap.add_argument("--words", type=int, default=60)
    args = ap.parse_args()
    soup = BeautifulSoup(args.artifact.read_text(encoding="utf-8"), "html.parser")
    roots = roots_of(soup, args.root)
    seen: Counter[str] = Counter()
    inline_seen: Counter[str] = Counter()

    def label(el: Tag) -> str:
        return el.name + "".join("." + c for c in el.get("class", [])) + (f"#{el['id']}" if el.get("id") else "")

    def walk(el: Tag, depth: int) -> None:
        if el.name in ("script", "style", "template"):
            return
        blocks = [c for c in el.children if isinstance(c, Tag) and c.name not in INLINE]
        for c in el.find_all(True):
            if c.name in INLINE and c.find_parent(lambda p: p.name not in INLINE) is el:
                inline_seen[label(c).split("#")[0]] += 1
        seen[label(el).split("#")[0]] += 1
        text = " ".join(el.get_text(" ", strip=True).split())
        print("  " * depth + label(el) + ("" if blocks else f": {text[:args.words]}"))
        if el.name == "svg":
            return
        for c in blocks:
            walk(c, depth + 1)

    if len(roots) > 1:
        print(f"--root {args.root!r} matches {len(roots)} elements: the converter must walk every one\n")
    for root in roots:
        walk(root, 0)
    print("\nblocks:", ", ".join(f"{k} x{v}" for k, v in sorted(seen.items())))
    print("inline:", ", ".join(f"{k} x{v}" for k, v in sorted(inline_seen.items())))
    ids = {el["id"] for root in roots for el in root.find_all(id=True)} | {r["id"] for r in roots if r.get("id")}
    targets = {a["href"][1:] for root in roots for a in root.find_all("a", href=True) if a["href"].startswith("#")}
    if targets:
        print("ids that links point at (each must stay a bookmark):", ", ".join(sorted(targets & ids)) or "none")
    if targets - ids:
        print("links to an id that does not exist in the content:", ", ".join("#" + t for t in sorted(targets - ids)))
    sheet = " ".join(str(st) for st in soup.find_all("style"))
    drawn = [m for m in ("::before", "::after", "counter(", "text-transform", "content:") if m in sheet]
    if drawn:
        print("the style sheet uses", ", ".join(drawn), "- look for text or case the page draws with CSS (it is not in the HTML)")
    if any(root.find("q") for root in roots):
        print("<q> is used: the browser draws its quotation marks (inline() writes them out)")
    hidden = [label(el) for root in roots for el in root.find_all(["button", "input", "select", "textarea"])]
    if hidden:
        print("interactive controls (left out of a Doc; name each in check_text.py --skip):", ", ".join(sorted(set(hidden))))


main()
