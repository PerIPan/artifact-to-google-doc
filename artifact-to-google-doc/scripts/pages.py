# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf"]
# ///
"""Check the pages of a Google Doc's PDF export against the pagination hints.

Finds every character of the page's text in the PDF (same order; list bullets and numbers are skipped) and places
the blocks that have no text (pictures) by the size of their pictures. Then reports:
- the page size and the number of pages
- whether each block that must start a page is first on its page
- every run of blocks that was to stay on one page but is split, and the page break that mends it
- runs longer than a page: they continue on the next page, no page break helps
- headings left as the last thing on a page
- every link inside the document: whether it lands on the page of its bookmark
- pages less than a quarter full (to look at on the contact sheets; not a failure)

Usage: uv run pages.py <export.pdf> <hints.json> [--breaks 12,57] [--json out.json] [--text-width 468]
       --breaks: the same list that was given to docx_patch.py for this PDF
Exit code 0 when nothing is left to do, 1 when another round is needed or a check failed.
"""
import argparse
import json
from pathlib import Path

import pymupdf

BULLETS = set("●○■•◦▪-–")
SURE = 40.0  # pt: an estimated position closer than this to a page end is not trusted
SLACK = 48.0  # pt: a split run taller than a page plus this cannot be brought onto one page
Place = tuple[int, float]  # page (from 0) and y on that page


def read_chars(doc: pymupdf.Document) -> list[tuple]:
    """Every character of the PDF that is not white space, in the order it was written: (c, page, x0, y0, x1, y1)."""
    chars = []
    for pno, page in enumerate(doc):
        raw = page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)
        for block in raw["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    for ch in span["chars"]:
                        if not ch["c"].isspace() and ch["c"] not in "​﻿":
                            chars.append((ch["c"], pno, *ch["bbox"]))
    return chars


def align(text: str, chars: list[tuple], hints: dict) -> tuple[list[int], int]:
    """The index among the PDF's characters of each character of the text, and how many header rows were repeated."""
    blocks = hints["blocks"]
    markers = {m["offset"]: m["list"] for m in hints["markers"]}
    heads = [(b["start"], b["start"] + b["len"], text[b["start"]:b["start"] + b["head_len"]]) for b in blocks if b.get("head_len")]
    where = [0] * len(text)
    repeated = k = 0
    for i, want in enumerate(text):
        if k and k < len(chars) and chars[k][1] != chars[k - 1][1]:  # a new page: a table's header row may be printed again
            for lo, hi, head in heads:
                if lo + len(head) < i < hi and "".join(c[0] for c in chars[k:k + len(head)]) == head:
                    k += len(head)
                    repeated += 1
                    break
        if i in markers and k < len(chars):  # a list entry starts here: the PDF prints its bullet or number first
            if markers[i] == "ul":
                if chars[k][0] in BULLETS or chars[k][0] != want:
                    k += 1
            else:
                j = k
                while j < len(chars) - 1 and (chars[j][0].isdigit() or chars[j][0].isalpha() and j - k < 3):
                    j += 1
                if chars[j][0] in ".)" and j > k:
                    k = j + 1
        if k >= len(chars) or chars[k][0] != want:
            got = "".join(c[0] for c in chars[k:k + 40])
            page_no = chars[min(k, len(chars) - 1)][1] + 1 if chars else 0
            raise SystemExit(f"text and PDF part at character {i}: page text {text[i:i + 40]!r}, PDF (page {page_no}) {got!r}. "
                             "Is this the PDF of the Doc made from this very page?")
        where[i] = k
        k += 1
    return where, repeated


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("hints", type=Path)
    ap.add_argument("--breaks", default="")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--text-width", type=float, default=468.0)
    args = ap.parse_args()
    hints = json.loads(args.hints.read_text(encoding="utf-8"))
    extra = [int(n) for n in args.breaks.split(",") if n.strip()]
    text, blocks = hints["text"], hints["blocks"]
    doc = pymupdf.open(args.pdf)
    chars = read_chars(doc)
    where, repeated = align(text, chars, hints)
    left = len(chars) - (where[-1] + 1 if where else 0)
    page_of = [chars[w][1] for w in where]
    top_of = [chars[w][3] for w in where]
    bottom_of = [chars[w][5] for w in where]
    size = doc[0].rect
    margin = (size.width - args.text_width) / 2
    height = size.height - 2 * margin
    print(f"{doc.page_count} pages, {size.width:.0f} x {size.height:.0f} pt; {len(text)} characters found in order"
          + (f"; {left} more characters in the PDF after the text" if left else "")
          + (f"; {repeated} table header rows printed again on a following page" if repeated else ""))

    # where each block sits: its top and its bottom. Text gives both. A block without text (a picture, a table of
    # pictures) is found among the PDF's pictures by size, between the blocks around it.
    images = [sorted((pymupdf.Rect(info["bbox"]) for info in page.get_image_info()), key=lambda r: (r.y0, r.x0)) for page in doc]
    taken: set[tuple[int, int]] = set()

    def find_picture(want: list[float], lo: Place, hi: Place) -> tuple[Place, Place] | None:
        for pno in range(lo[0], hi[0] + 1):
            for n, r in enumerate(images[pno]):
                if (pno, n) in taken or abs(r.width - want[0]) > 3 or abs(r.height - want[1]) > 3:
                    continue
                if (pno == lo[0] and r.y0 < lo[1] - 6) or (pno == hi[0] and r.y1 > hi[1] + 6):
                    continue
                taken.add((pno, n))
                return (pno, r.y0), (pno, r.y1)
        return None

    place: dict[int, tuple[Place, Place]] = {}
    unplaced: list[int] = []
    last: Place = (0, 0.0)
    for b in blocks:
        i, s, n = b["i"], b["start"], b["len"]
        if n:
            place[i] = ((page_of[s], top_of[s]), (page_of[s + n - 1], bottom_of[s + n - 1]))
        elif b.get("imgs"):
            hi: Place = (page_of[s], top_of[s]) if s < len(text) else (doc.page_count - 1, size.height)
            found = [find_picture(want, last, hi) for want in b["imgs"]]
            if all(found):
                place[i] = (min(f[0] for f in found), max(f[1] for f in found))
            else:
                unplaced.append(i)
        if i in place:
            last = max(last, place[i][1])
    has_body = [bool(b["len"] or b.get("imgs")) for b in blocks]

    def placed_from(i: int) -> int | None:
        return next((j for j in range(i, len(blocks)) if j in place), None)

    def placed_before(i: int) -> int | None:
        return next((j for j in range(i - 1, -1, -1) if j in place), None)

    def starts_page(i: int) -> bool:
        """Nothing of the document comes before block i on its page."""
        prev = placed_before(i)
        return prev is None or place[prev][1][0] < place[i][0][0]

    def cont(pl: Place) -> float:
        """A place as one number down the whole document, margins left out."""
        return pl[0] * height + pl[1] - margin

    # page starts
    wanted = sorted(set(hints["breaks"]) | set(extra))
    bad_starts = [i for i in wanted if (j := placed_from(i)) is not None and not starts_page(j)]
    print(f"page starts: {len(wanted) - len(bad_starts)} of {len(wanted)} are first on their page"
          + ("" if not bad_starts else f"; NOT: {[(i, blocks[i]['words'][:30]) for i in bad_starts]}"))
    section_of = {i: max([w for w in wanted if w <= i], default=-1) for i in range(len(blocks))}

    # runs kept on one page
    spans: dict[int, tuple[int, int]] = {}  # run's first block -> its first and last placed block
    split, tall, whole = [], [], 0
    for a, b in hints["groups"]:
        inside = [j for j in range(a, b + 1) if j in place]
        if not inside:
            whole += 1
            continue
        spans[a] = (inside[0], inside[-1])
        top, bottom = place[inside[0]][0], place[inside[-1]][1]
        if top[0] == bottom[0]:
            whole += 1
            continue
        extent = cont(bottom) - cont(top)
        item = {"first": a, "last": b, "pages": [top[0] + 1, bottom[0] + 1], "words": blocks[a]["words"][:50],
                "section": section_of[a], "y": round(top[1], 1), "extent": round(extent)}
        room = margin + height - top[1]  # what its first page still offers
        if starts_page(inside[0]) or (extent > height + SLACK and room >= height / 4):
            tall.append(item)
        else:
            split.append(item)
    print(f"kept on one page: {whole} of {len(hints['groups'])} runs")
    for item in tall:
        print(f"  longer than a page (pages {item['pages'][0]}-{item['pages'][1]}, about {item['extent']} pt of {height:.0f}): "
              f"blocks {item['first']}-{item['last']} {item['words']!r}; it continues on the next page")
    for item in split:
        print(f"  SPLIT pages {item['pages'][0]}-{item['pages'][1]} (starts at y={item['y']}): "
              f"blocks {item['first']}-{item['last']} {item['words']!r}")

    # which page breaks to add: per section, the first split run for certain, then the runs after it as far as the
    # shifted layout can be told with a margin (everything after a new break moves down by the same amount)
    suggest, guessed = [], []
    split_firsts = {item["first"] for item in split}
    for sec in sorted({section_of[a] for a in spans}):
        shift, started, made = 0.0, False, 0
        for a, _ in hints["groups"]:
            if a not in spans or section_of[a] != sec:
                continue
            top, bottom = cont(place[spans[a][0]][0]), cont(place[spans[a][1]][1])
            if not started:
                if a in split_firsts:
                    suggest.append(a)
                    shift, started = height - top % height, True
                continue
            top, bottom = top + shift, bottom + shift
            if bottom - top > height - 20 or made >= 3:
                break
            if int(top // height) == int(bottom // height):
                if height - bottom % height < SURE:
                    break
                continue
            if bottom % height < SURE or top % height < 5:
                break
            suggest.append(a)
            guessed.append(a)
            shift += height - top % height
            made += 1

    # headings left at the foot of a page: the page break goes before the first heading of that run of headings
    stranded, for_headings = [], []
    for b in blocks:
        i = b["i"]
        nxt = next((j for j in range(i + 1, len(blocks)) if has_body[j]), None)
        if b["kind"] != "lead" or i not in place or nxt is None or nxt not in place or nxt in wanted:
            continue
        if place[i][1][0] == place[nxt][0][0]:
            continue
        first = i
        while first > 0 and blocks[first - 1]["kind"] == "lead" and first - 1 in place:
            first -= 1
        mendable = not starts_page(first)
        stranded.append((i, place[i][1][0] + 1, b["words"][:40]) + (() if mendable else ("what follows does not fit under it",)))
        if mendable and first not in wanted and first not in suggest:
            suggest.append(first)
            for_headings.append(first)
    print(f"headings left as the last text on a page: {len(stranded)}" + ("" if not stranded else f" {stranded}"))

    # a page break that was not needed: the run would have fitted on the page before
    unneeded = []
    ends = {a: b for a, b in hints["groups"]}
    for i in extra:
        if i not in spans or any(has_body[j] and j not in place for j in range(i, ends[i] + 1)):
            continue
        first, final = spans[i]
        prev = placed_before(first)
        if prev is None or not starts_page(first):
            continue
        before = place[prev][1]
        free = margin + height - before[1]
        need = cont(place[final][1]) - cont(place[first][0]) + 24
        if before[0] == place[first][0][0] - 1 and need < free:
            unneeded.append(i)
            print(f"  page break before block {i} was not needed: {need:.0f} pt would fit in the {free:.0f} pt left on page {before[0] + 1}")
    if suggest or unneeded:
        keep = [i for i in extra if i not in unneeded]
        print(f"next round: --breaks {','.join(map(str, sorted(set(keep) | set(suggest))))}"
              + (f"   (by estimate: {guessed})" if guessed else "") + (f"   (for headings: {for_headings})" if for_headings else ""))
    if unplaced:
        print(f"pictures not found in the PDF by their size: blocks {unplaced} (their page is taken from the text around them)")

    # links inside the document
    names = {}
    try:
        names = doc.resolve_names()
    except Exception as err:  # noqa: BLE001
        print("could not read the PDF's link targets:", err)
    marks = {m["id"]: m for m in hints["bookmarks"]}

    def pages_of_mark(mark: dict) -> set[int]:
        i, at = mark["block"], min(mark["offset"], len(text) - 1)
        if blocks[i]["len"]:
            return {page_of[at]}
        if i in place:  # a bookmark on a picture
            return {place[i][0][0]}
        return {page_of[max(at - 1, 0)], page_of[at]}

    first_on_page: dict[int, int] = {}
    for i, p in enumerate(page_of):
        first_on_page.setdefault(p, i)
    link_at = sorted(hints["links"], key=lambda item: item["offset"])
    ok = wrong = unresolved = unmatched = 0
    seen = set()
    problems = []
    for pno, page in enumerate(doc):
        for link in page.get_links():
            if link["kind"] not in (pymupdf.LINK_GOTO, pymupdf.LINK_NAMED):
                continue
            rect = link["from"]
            hit = None  # which character of the text does the link cover?
            for i in range(first_on_page.get(pno, len(text)), len(text)):
                if page_of[i] != pno:
                    break
                c = chars[where[i]]
                if rect.x0 - 0.5 <= (c[2] + c[4]) / 2 <= rect.x1 + 0.5 and rect.y0 - 0.5 <= (c[3] + c[5]) / 2 <= rect.y1 + 0.5:
                    hit = i
                    break
            src = next((item for item in link_at if hit is not None and item["offset"] <= hit < item["offset"] + max(item["len"], 1)), None)
            if src is None:
                unmatched += 1
                continue
            seen.add(src["offset"])
            dest_page = link.get("page", -1)
            if link["kind"] == pymupdf.LINK_NAMED:
                target = names.get(link.get("nameddest") or link.get("name") or "")
                if target is not None:
                    dest_page = target.get("page", -1)
                elif dest_page is None or dest_page < 0:
                    unresolved += 1
                    continue
            if dest_page in pages_of_mark(marks[src["to"]]):
                ok += 1
            else:
                wrong += 1
                problems.append((src["to"], pno + 1, dest_page + 1, sorted(p + 1 for p in pages_of_mark(marks[src["to"]]))))
    lost = len(hints["links"]) - len(seen)
    print(f"links inside the document: {len(hints['links'])} in the page; in the PDF {ok} land on their bookmark's page, "
          f"{wrong} on another page, {unresolved} have no target, {unmatched} could not be matched to a link of the page; "
          f"{lost} links of the page not found in the PDF")
    for p in problems[:12]:
        print(f"  link to {p[0]} on page {p[1]} lands on page {p[2]}, its bookmark is on page {p[3]}")

    # pages with little on them
    low: dict[int, float] = {}
    for c in chars:
        low[c[1]] = max(low.get(c[1], margin), c[5])
    for pno, rects in enumerate(images):
        for r in rects:
            low[pno] = max(low.get(pno, margin), r.y1)
    thin = [(p + 1, round(max(low.get(p, margin) - margin, 0) / height * 100)) for p in range(doc.page_count - 1)]
    thin = [(p, share) for p, share in thin if share < 25]
    if thin:
        print("pages less than a quarter full (look at them): " + ", ".join(f"page {p} ({share}%)" for p, share in thin))

    todo = bool(suggest or unneeded or bad_starts or wrong or unresolved or unmatched or lost)
    print("RESULT:", "another round or a fix is needed" if todo else "pages are in order")
    if args.json:
        args.json.write_text(json.dumps({
            "pages": doc.page_count, "split": split, "tall": tall, "suggest": sorted(suggest), "unneeded": unneeded,
            "stranded": stranded, "bad_starts": bad_starts, "unplaced": unplaced, "thin": thin,
            "links": {"ok": ok, "wrong": wrong, "unresolved": unresolved, "unmatched": unmatched, "lost": lost}}, indent=1))
    raise SystemExit(1 if todo else 0)


main()
