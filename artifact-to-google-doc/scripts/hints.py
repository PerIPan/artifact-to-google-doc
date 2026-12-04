# /// script
# requires-python = ">=3.11"
# dependencies = ["beautifulsoup4"]
# ///
"""Pagination hints for a converted page (the HTML that goes to Google).

Reads the page made with gdoc_html.py, writes a JSON file with, for the page's top-level blocks:
- which blocks start a new page (the first block of each section marked data-sec, except after an opener:
  what comes before it, the section before or the blocks above the first section, is under 300 characters
  and holds no table and no picture)
- which runs of blocks must stay on one page (a table or picture with the headings before it and the legend or
  short note after it)
- which tables have a header row (every cell of the first row is a th)
- every bookmark (element id) and every link to one, with its place in the text
- for a block without text (a picture, a table of pictures): the sizes of its pictures, to find it in the PDF

Places are counted in characters of the body text without white space, so they can be found again in any export
of the Google Doc.
Usage: uv run hints.py <doc.html> <hints.json> [--note-max 450] [--opener-max 300]
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup, Comment, NavigableString


def squeeze(text: str) -> str:
    """The text without white space and zero-width characters: the form in which every export is compared."""
    return "".join(ch for ch in text if not ch.isspace() and ch not in "\u200b\ufeff")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("page", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--note-max", type=int, default=450, help="a note with more characters may part from its table")
    ap.add_argument("--opener-max", type=int, default=300, help="a section shorter than this shares its page with the next")
    args = ap.parse_args()
    src, out, NOTE_MAX, OPENER_MAX = args.page, args.out, args.note_max, args.opener_max
    soup = BeautifulSoup(src.read_text(encoding="utf-8"), "html.parser")
    pos = 0
    chunks: list[str] = []
    bookmarks: list[dict] = []
    links: list[dict] = []
    markers: list[dict] = []
    blocks: list[dict] = []
    current = -1

    def walk(node) -> None:
        nonlocal pos
        if isinstance(node, Comment):
            return
        if isinstance(node, NavigableString):
            text = squeeze(str(node))
            chunks.append(text)
            pos += len(text)
            return
        if node.get("id"):
            bookmarks.append({"id": node["id"], "offset": pos, "block": current})
        if node.name == "li" and node.parent.name in ("ul", "ol"):
            markers.append({"offset": pos, "list": node.parent.name})
        link = None
        if node.name == "a" and node.get("href", "").startswith("#"):
            link = {"to": node["href"][1:], "offset": pos}
            links.append(link)
        for child in node.children:
            walk(child)
        if link is not None:
            link["len"] = pos - link["offset"]

    for el in soup.body.find_all(recursive=False):
        current = len(blocks)
        start = pos
        walk(el)
        cls = el.get("class", [])
        if el.name == "table":
            kind = "table"
        elif el.name in ("ul", "ol"):
            kind = "list"
        elif el.name == "p" and "pic" in cls:
            kind = "pic"
        elif el.name == "p" and pos == start and not el.find("img"):
            kind = "gap"
        elif el.name in ("h1", "h2", "h3", "h4") or (el.name == "p" and ({"kicker", "cap", "when"} & set(cls))):
            kind = "lead"
        elif el.name == "p" and "legend" in cls:
            kind = "legend"
        elif el.name == "p" and "note" in cls:
            kind = "note"
        else:
            kind = "text"
        first_row = el.find("tr") if el.name == "table" else None
        cells = first_row.find_all(["th", "td"], recursive=False) if first_row is not None else []
        head = bool(cells) and all(c.name == "th" for c in cells) and len(el.find_all("tr")) > 1
        imgs = []
        if pos == start:  # no text: its pictures are what the PDF check can find
            for im in el.find_all("img"):
                size = re.search(r"width:\s*([\d.]+)pt.*?height:\s*([\d.]+)pt", im.get("style", ""))
                if size:
                    imgs.append([float(size.group(1)), float(size.group(2))])
        blocks.append({"i": current, "tag": el.name, "cls": " ".join(cls), "kind": kind, "start": start, "len": pos - start,
                       "sec": el.get("data-sec") == "1", "head": head, "caption": el.name == "p" and "cap" in cls,
                       "head_len": len(squeeze(first_row.get_text())) if head else 0, "imgs": imgs,
                       "words": " ".join(el.get_text(" ").split())[:60]})

    # where a page starts
    starts = [b["i"] for b in blocks if b["sec"]]
    breaks = []
    for n, i in enumerate(starts):
        prev = blocks[starts[n - 1]:i] if n > 0 else blocks[:i]
        opener = sum(b["len"] for b in prev) < OPENER_MAX and not any(b["kind"] in ("table", "pic") for b in prev)
        if i == 0 or opener:
            continue
        breaks.append(i)

    # what stays on one page
    groups: list[list[int]] = []
    i = 0
    while i < len(blocks):
        if blocks[i]["kind"] not in ("table", "pic"):
            i += 1
            continue
        first = i
        while first > 0 and blocks[first - 1]["kind"] == "lead":
            first -= 1
        last = i
        j = i + 1
        while j < len(blocks):
            k = blocks[j]["kind"]
            if k in ("gap", "legend", "table", "pic") or (k == "note" and blocks[j]["len"] <= NOTE_MAX):
                if k != "gap":
                    last = j
                j += 1
            elif blocks[j]["caption"] and j + 1 < len(blocks) and blocks[j + 1]["kind"] in ("table", "pic"):
                j += 1
            else:
                break
        groups.append([first, last])
        i = last + 1

    text = "".join(chunks)
    ids = {b["id"] for b in bookmarks}
    targets = {link["to"] for link in links}
    missing = sorted(targets - ids)
    if missing:
        raise SystemExit(f"links to bookmarks that do not exist: {missing}")
    used = [b for b in bookmarks if b["id"] in targets]
    twice = sorted({b["id"] for b in used if sum(1 for o in used if o["id"] == b["id"]) > 1})
    if twice:
        raise SystemExit(f"bookmarks written twice in the page: {twice}")
    out.write_text(json.dumps({
        "chars": len(text), "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "text": text, "markers": markers,
        "blocks": blocks, "breaks": breaks, "groups": groups,
        "headers": [b["i"] for b in blocks if b["head"]],
        "bookmarks": used, "links": links}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(blocks)} blocks, {len(text)} characters; page starts at blocks {breaks}")
    print(f"{len(groups)} runs kept on one page; {sum(b['head'] for b in blocks)} tables with a header row; "
          f"{len(used)} bookmarks, {len(links)} links")
    for a, b in groups:
        print(f"  keep {a:3d}-{b:3d}  {blocks[a]['words'][:44]!r} .. {blocks[b]['kind']}")


main()
