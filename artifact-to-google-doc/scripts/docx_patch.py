# /// script
# requires-python = ">=3.11"
# dependencies = ["lxml"]
# ///
"""Add pagination and bookmarks to the Word export of a Google Doc, ready to be imported into Google Docs again.

Google's import of HTML keeps no page break and writes no bookmark targets. This script takes the Doc's own Word
export (so every style, table and picture is Google's) and adds, from the hints file:
- the page size and margins
- "page break before" on the first paragraph of each block that starts a page
- "keep with next" through each run of blocks that must stay on one page
- rows that never split across pages, and a repeated header row on tables that have one
- a bookmark at every link target, and the links pointed at them

Usage: uv run docx_patch.py <export.docx> <hints.json> <out.docx> [--page a4|letter] [--breaks 12,57]
       --breaks: more block numbers (as in the hints file) that start a new page; pages.py prints the list
       --text-width: the width in pt the page was built for (gdoc_html.TEXT_WIDTH, 468)
"""
import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path

from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
PAGES = {"a4": (11906, 16838), "letter": (12240, 15840)}  # twips
PPR_ORDER = ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr",
             "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap",
             "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd", "snapToGrid",
             "spacing", "ind", "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc", "textDirection",
             "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr", "sectPr", "pPrChange"]


def q(name: str) -> str:
    return f"{{{W}}}{name}"


def squeeze(text: str) -> str:
    """The text without white space and zero-width characters: the form in which every export is compared."""
    return "".join(ch for ch in text if not ch.isspace() and ch not in "\u200b\ufeff")


def para_text(p) -> str:
    return squeeze("".join(t.text or "" for t in p.iter(q("t"))))


def set_ppr(p, name: str) -> None:
    """Switch a paragraph property on, at its place in the schema's order."""
    ppr = p.find(q("pPr"))
    if ppr is None:
        ppr = etree.Element(q("pPr"))
        p.insert(0, ppr)
    el = ppr.find(q(name))
    if el is None:
        el = etree.Element(q(name))
        rank, at = PPR_ORDER.index(name), 0
        for n, child in enumerate(ppr):
            tag = etree.QName(child).localname
            if tag in PPR_ORDER and PPR_ORDER.index(tag) < rank:
                at = n + 1
        ppr.insert(at, el)
    el.set(q("val"), "1")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", type=Path)
    ap.add_argument("hints", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--page", choices=sorted(PAGES), default="a4")
    ap.add_argument("--breaks", default="")
    ap.add_argument("--text-width", type=float, default=468.0)
    args = ap.parse_args()
    TEXT_WIDTH = round(args.text_width * 20)  # twips
    hints = json.loads(args.hints.read_text(encoding="utf-8"))
    extra = [int(n) for n in args.breaks.split(",") if n.strip()]

    zin = zipfile.ZipFile(args.src)
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
    root = etree.fromstring(zin.read("word/document.xml"), parser)
    body = root.find(q("body"))

    # every paragraph in reading order, with its place in the text
    paras = list(body.iter(q("p")))
    starts, pos = {}, 0
    texts = []
    for p in paras:
        t = para_text(p)
        starts[p] = (pos, len(t))
        texts.append(t)
        pos += len(t)
    text = "".join(texts)
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != hints["sha256"]:
        want = hints["text"]
        at = next((i for i, (x, y) in enumerate(zip(text, want)) if x != y), min(len(text), len(want)))
        raise SystemExit(f"the Word file's text ({len(text)} characters) is not the page's text ({hints['chars']}): "
                         f"they part at character {at}, after {want[max(0, at - 30):at]!r}: "
                         f"Word file {text[at:at + 40]!r}, page {want[at:at + 40]!r}. "
                         "Is this the export of the Doc made from this very page?")

    # top-level blocks of the Word file, matched to the page's blocks
    dblocks = []
    for el in body:
        tag = etree.QName(el).localname
        if tag not in ("p", "tbl"):
            continue
        ps = [el] if tag == "p" else list(el.iter(q("p")))
        dblocks.append({"el": el, "tag": tag, "start": starts[ps[0]][0], "len": sum(starts[p][1] for p in ps),
                        "pic": el.find(f".//{q('drawing')}") is not None})
    mapped: dict[int, list[int]] = {}
    k = 0
    for b in hints["blocks"]:
        if b["len"] == 0:
            if b.get("imgs") or b["kind"] == "pic":  # a picture paragraph, or a table that holds only pictures
                want = "tbl" if b["tag"] == "table" else "p"
                while k < len(dblocks) and not dblocks[k]["pic"]:
                    if dblocks[k]["len"]:
                        raise SystemExit(f"block {b['i']}: a picture was expected before character {dblocks[k]['start']}")
                    k += 1
                if k >= len(dblocks) or dblocks[k]["tag"] != want or dblocks[k]["len"]:
                    raise SystemExit(f"block {b['i']}: its picture {'table' if want == 'tbl' else 'paragraph'} "
                                     "was not found in the Word file")
                mapped[b["i"]] = [k]
                k += 1
            elif k < len(dblocks) and dblocks[k]["len"] == 0 and not dblocks[k]["pic"]:
                mapped[b["i"]] = [k]
                k += 1
            else:
                mapped[b["i"]] = []
            continue
        while k < len(dblocks) and dblocks[k]["len"] == 0 and not dblocks[k]["pic"]:
            k += 1
        if k >= len(dblocks):
            raise SystemExit(f"block {b['i']} ({b['words']!r}) was not found in the Word file")
        if dblocks[k]["start"] != b["start"]:
            raise SystemExit(f"block {b['i']} ({b['words']!r}) starts at {b['start']}, the Word file at {dblocks[k]['start']}")
        got, took = 0, []
        while got < b["len"]:
            got += dblocks[k]["len"]
            took.append(k)
            k += 1
        if got != b["len"]:
            raise SystemExit(f"block {b['i']} ({b['words']!r}): {b['len']} characters, the Word file has {got}")
        mapped[b["i"]] = took

    report = {}

    # 1. page
    width, height = PAGES[args.page]
    side = (width - TEXT_WIDTH) // 2
    sect = body.find(q("sectPr"))
    size, margins = sect.find(q("pgSz")), sect.find(q("pgMar"))
    size.set(q("w"), str(width))
    size.set(q("h"), str(height))
    for edge in ("left", "right", "top", "bottom"):
        margins.set(q(edge), str(side))
    report["page"] = f"{args.page}, margins {side / 20:.1f} pt, text {TEXT_WIDTH / 20:.0f} x {(height - 2 * side) / 20:.1f} pt"

    # 2. rows stay whole; header rows repeat
    rows = 0
    for tr in body.iter(q("tr")):
        trpr = tr.find(q("trPr"))
        if trpr is None:
            trpr = etree.Element(q("trPr"))
            tr.insert(0, trpr)
        cant = trpr.find(q("cantSplit"))
        if cant is None:
            cant = etree.SubElement(trpr, q("cantSplit"))
        cant.set(q("val"), "1")
        rows += 1
    heads = 0
    for i in hints["headers"]:
        (d,) = mapped[i]
        first = dblocks[d]["el"].find(q("tr"))
        head = first.find(q("trPr")).find(q("tblHeader"))
        if head is None:
            head = etree.SubElement(first.find(q("trPr")), q("tblHeader"))
        head.set(q("val"), "1")
        heads += 1
    report["rows that stay whole"], report["repeated header rows"] = rows, heads

    # 3. page starts
    made = 0
    for i in sorted(set(hints["breaks"]) | set(extra)):
        if i not in mapped:
            raise SystemExit(f"--breaks {i}: the page has blocks 0 to {len(hints['blocks']) - 1}")
        if not mapped[i]:
            raise SystemExit(f"--breaks {i}: block {i} is an empty spacer; name the block after it")
        d = mapped[i][0]
        el = dblocks[d]["el"]
        if dblocks[d]["tag"] == "p":
            set_ppr(el, "pageBreakBefore")
        else:  # a table cannot carry the break: an empty 1 pt paragraph before it does
            p = etree.Element(q("p"))
            ppr = etree.SubElement(p, q("pPr"))
            etree.SubElement(ppr, q("pageBreakBefore")).set(q("val"), "1")
            sp = etree.SubElement(ppr, q("spacing"))
            for key, val in (("before", "0"), ("after", "0"), ("line", "20"), ("lineRule", "exact")):
                sp.set(q(key), val)
            etree.SubElement(etree.SubElement(ppr, q("rPr")), q("sz")).set(q("val"), "2")
            el.addprevious(p)
        made += 1
    report["page starts"] = made

    # 4. runs that stay on one page
    kept = 0
    for a, b in hints["groups"]:
        ds = [d for i in range(a, b + 1) for d in mapped[i]]
        if not ds:
            continue
        lo, hi = min(ds), max(ds)
        for d in range(lo, hi + 1):
            el = dblocks[d]["el"]
            if dblocks[d]["tag"] == "p":
                if d < hi:
                    set_ppr(el, "keepNext")
                    kept += 1
                continue
            trs = el.findall(q("tr"))
            for n, tr in enumerate(trs):
                if d == hi and n == len(trs) - 1:
                    break
                for p in tr.iter(q("p")):
                    set_ppr(p, "keepNext")
                    kept += 1
    report["paragraphs kept with the next"] = kept

    # 5. bookmarks and the links to them
    names: dict[str, str] = {}
    block_paras = {i: [p for d in ds for p in ([dblocks[d]["el"]] if dblocks[d]["tag"] == "p" else dblocks[d]["el"].iter(q("p")))]
                   for i, ds in mapped.items()}
    inside = 0
    for n, mark in enumerate(hints["bookmarks"]):
        # Word: up to 40 characters, letters, digits and underscores. The number keeps every name its own.
        names[mark["id"]] = f"bm_{n}_" + re.sub(r"[^A-Za-z0-9_]", "_", mark["id"])[:28]
        name = names[mark["id"]]
        cands = block_paras[mark["block"]]
        if not cands:
            raise SystemExit(f"bookmark {mark['id']}: its block {mark['block']} was not found in the Word file")
        exact = [p for p in cands if starts[p][0] == mark["offset"] and starts[p][1] > 0]
        within = [p for p in cands if starts[p][0] <= mark["offset"] < starts[p][0] + starts[p][1]]
        if hints["blocks"][mark["block"]]["len"] == 0 or exact or not within:
            target = exact[0] if exact else cands[0]
        else:
            target = within[0]
            inside += 1
        begin = etree.Element(q("bookmarkStart"))
        begin.set(q("id"), str(1000 + n))
        begin.set(q("name"), name)
        end = etree.Element(q("bookmarkEnd"))
        end.set(q("id"), str(1000 + n))
        ppr = target.find(q("pPr"))
        at = 0 if ppr is None else list(target).index(ppr) + 1
        target.insert(at, begin)
        target.insert(at + 1, end)
    links = [h for h in body.iter(q("hyperlink")) if h.get(q("anchor")) is not None]
    if len(links) != len(hints["links"]):
        raise SystemExit(f"{len(links)} links inside the Word file, {len(hints['links'])} in the page")
    seen: dict[str, str] = {}
    for h, link in zip(links, hints["links"]):
        old = h.get(q("anchor"))
        if seen.setdefault(old, link["to"]) != link["to"]:
            raise SystemExit(f"Google's bookmark {old} stands for two targets: {seen[old]} and {link['to']}")
        h.set(q("anchor"), names[link["to"]])
    report["bookmarks"] = f"{len(names)} ({inside} inside a paragraph, placed at its start)"
    report["links to bookmarks"] = len(links)

    # 6. list entries: no single line left alone on a page; the number or bullet in the size of its text.
    #    Google's import of HTML leaves widow and orphan control off for list entries and gives every number 11 pt;
    #    the number's look is read from the list's definition (numbering.xml), not from the paragraph.
    listed = 0
    sizes: dict[tuple[str, str], set[str]] = {}  # (list, level) -> the sizes of its entries
    for p in paras:
        ppr = p.find(q("pPr"))
        if ppr is None or ppr.find(q("numPr")) is None:
            continue
        set_ppr(p, "widowControl")
        listed += 1
        num = ppr.find(q("numPr")).find(q("numId")).get(q("val"))
        depth = ppr.find(q("numPr")).find(q("ilvl"))
        depth = "0" if depth is None else depth.get(q("val"))
        first = next((r for r in p.iter(q("r")) if r.find(q("t")) is not None), None)
        size = None if first is None or first.find(q("rPr")) is None else first.find(q("rPr")).find(q("sz"))
        sizes.setdefault((num, depth), set()).add("" if size is None else size.get(q("val")))
    has_lists = "word/numbering.xml" in zin.namelist()
    numbering = etree.fromstring(zin.read("word/numbering.xml"), parser) if has_lists else etree.Element(q("numbering"))
    abstract = {n.get(q("numId")): n.find(q("abstractNumId")).get(q("val")) for n in numbering.findall(q("num"))}
    resized = 0
    for (num, depth), found in sizes.items():
        if len(found) != 1 or "" in found:
            continue  # entries of mixed size, or of the body's size (no size of their own): left as they are
        (size,) = found
        for a in numbering.findall(q("abstractNum")):
            if a.get(q("abstractNumId")) != abstract.get(num):
                continue
            level = next((lvl for lvl in a.findall(q("lvl")) if lvl.get(q("ilvl")) == depth), None)
            if level is None:
                continue
            rpr = level.find(q("rPr"))
            if rpr is None:
                rpr = etree.SubElement(level, q("rPr"))
            for tag in ("sz", "szCs"):
                el = rpr.find(q(tag))
                if el is None:
                    el = etree.SubElement(rpr, q(tag))
                if el.get(q("val")) != size:
                    el.set(q("val"), size)
                    resized += tag == "sz"
    report["list entries"] = f"{listed} with widow and orphan control; {resized} list levels with their number in the text's size"

    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "word/document.xml":
                zout.writestr(item, data)
            elif item.filename == "word/numbering.xml":
                zout.writestr(item, etree.tostring(numbering, xml_declaration=True, encoding="UTF-8", standalone=True))
            else:
                zout.writestr(item, zin.read(item.filename))
    for key, val in report.items():
        print(f"{key}: {val}")
    print(f"wrote {args.out} ({args.out.stat().st_size} bytes), sha256 {hashlib.sha256(args.out.read_bytes()).hexdigest()}")


main()
