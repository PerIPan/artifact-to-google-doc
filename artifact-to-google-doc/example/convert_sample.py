# /// script
# requires-python = ">=3.11"
# dependencies = ["beautifulsoup4"]
# ///
"""The converter for sample-artifact.html: a worked example to copy and adapt for another artifact.

Usage: uv run convert_sample.py sample-artifact.html build/measure.json build/converted.html
       (build/measure.json and build/shots/ come from
        scripts/render.py sample-artifact.html build --shot svg.flow --tables table.data --root div.page)

How it is built, and what to keep when you write your own:
- one function per component of the artifact; block() sends each element to its function
- an element with no rule raises an error, at any depth: nothing is dropped silently
- no word is changed; what the artifact draws with CSS is written out with gen()
- every id that a link points at is kept as a bookmark (doc.note_id for blocks; inline() keeps the ids in running text)
- what a Doc cannot hold (the Print button) is left out here and named in check_text.py --skip
"""
import json
import os
import sys
from pathlib import Path

from bs4 import BeautifulSoup, Tag

# the library sits in the skill's scripts folder; a converter kept elsewhere names it: GDOC_SCRIPTS=<skill>/scripts
sys.path.insert(0, os.environ.get("GDOC_SCRIPTS") or str(Path(__file__).resolve().parent.parent / "scripts"))
from gdoc_html import (NO, TEXT_WIDTH, Doc, bar_img, base_css, cell, classes, gen, img, inline, kids, rgb,  # noqa: E402
                       spread, stack_img, style_of, text_of)

SRC, MEASURE, OUT = (Path(a) for a in sys.argv[1:4])
# no drawings and no tables in an artifact: render.py is not needed, and the converter runs without measures
measure = json.loads(MEASURE.read_text(encoding="utf-8")) if MEASURE.exists() else {"shots": [], "tables": []}
shots = iter(measure["shots"])
tables = iter(measure["tables"])

# the artifact's own colours, read from its :root rule
PAL = {"ink": "#16202e", "muted": "#5b667a", "rule": "#d6dbe4", "accent": "#1d5fa8", "accent-soft": "#dbe7f5",
       "good": "#2f7d4f", "warn": "#c9772b", "grey": "#9aa5b6"}
RULE, INK = f"0.75pt solid {PAL['rule']}", f"0.75pt solid {PAL['ink']}"
PIC_W = TEXT_WIDTH - 4  # Google sets a full-width picture a few points past the text edge
MINI_W = 34.0

doc = Doc()


def colour(value: str):
    """var(--name) -> rgb."""
    return rgb(PAL[value.strip()[len("var(--"):-1]])


def mini_bar(span: Tag) -> str:
    """Inline rule: the small bar beside a number in a table."""
    st = style_of(span.find("i"))
    return bar_img(float(st["width"].rstrip("%")) / 100, rgb(PAL["accent"]), rgb(PAL["accent-soft"]), MINI_W, 4) + "&nbsp;&nbsp;"


RULES = {"span.mini": mini_bar}


def text(el: Tag, **kw) -> str:
    return inline(el, RULES, **kw).strip()


def stats(el: Tag) -> None:
    """A grid of key figures -> one table row, a rule above."""
    items = kids(el)
    width = TEXT_WIDTH / len(items)
    cells = []
    for item in items:
        big, small = item.find("b", recursive=False), item.find("span", recursive=False)
        cells.append(cell(f'<p class="fignum">{doc.anchors()}{text(big)}</p><p class="figcap">{text(small)}</p>',
                          top=f"1.5pt solid {PAL['ink']}", pad="8pt 10pt 0pt 0pt", width=width))
    doc.table([f"<tr>{''.join(cells)}</tr>"])


def contents(el: Tag) -> None:
    """The contents links, side by side in the artifact -> one line, a dot between them."""
    links = [f'<a href="{a["href"]}" class="plain">{text(a)}</a>' for a in kids(el)]
    doc.p(f" {gen('&middot;')} ".join(links), "toc")


def bars(el: Tag) -> None:
    """CSS bars -> a table: the name, the value, the bar as a picture."""
    name_w, val_w = 150.0, 50.0
    bar_w = TEXT_WIDTH - name_w - val_w - 12
    rows = []
    for bar in kids(el):
        name, val, track = (bar.find("span", class_=c, recursive=False) for c in ("name", "val", "track"))
        share = float(style_of(track.find("span", class_="fill"))["width"].rstrip("%")) / 100
        picture = bar_img(share, rgb(PAL["accent"]), rgb(PAL["accent-soft"]), bar_w, 8, f"{text_of(name)}: {text_of(val)}")
        rows.append("<tr>"
                    + cell(f'<p class="tight">{doc.anchors()}{text(name)}</p>', pad="2.5pt 6pt 2.5pt 0pt", width=name_w, valign="middle")
                    + cell(f'<p class="val">{text(val)}</p>', pad="2.5pt 0pt", width=val_w, align="right", valign="middle")
                    + cell(f'<p class="tight">{picture}</p>', pad="2.5pt 0pt 2.5pt 12pt", width=bar_w + 12, valign="middle")
                    + "</tr>")
    doc.table(rows)


def stack(el: Tag, legend: Tag | None) -> None:
    """A stacked bar and its key -> a picture and a line of colour squares."""
    parts = [(float(style_of(i)["flex"]), colour(style_of(i)["background"])) for i in el.find_all("i", recursive=False)]
    doc.pic(stack_img(parts, PIC_W, 12, text_of(legend) if legend is not None else el.get("aria-label", "")))
    if legend is not None:
        doc.legend([(colour(style_of(s.find("i", recursive=False))["background"]), text(s, skip=("i",)))
                    for s in legend.find_all("span", recursive=False)])


def data_table(table: Tag) -> None:
    """A data table -> the same table, column widths in the browser's proportions."""
    m = next(tables)
    widths = spread(m["cols"])
    body = table.find("tbody").find_all("tr", recursive=False)
    # a column with small bars needs room for the bar, a gap and its longest number on one line
    longest: dict[int, int] = {}
    for col in range(len(widths)):
        numbers = [text_of(tr.find_all("td", recursive=False)[col]) for tr in body
                   if tr.find_all("td", recursive=False)[col].find("span", class_="mini")]
        if numbers:
            longest[col] = max(len(n) for n in numbers)
            need = MINI_W + 7 + longest[col] * 5.4 + 6
            if widths[col] < need:
                widths[0] -= need - widths[col]
                widths[col] = need
    rows = []
    for tr in table.find("thead").find_all("tr", recursive=False) + body:
        cells = []
        for i, c in enumerate(tr.find_all(["th", "td"], recursive=False)):
            num, head = "n" in classes(c), c.name == "th"
            after = tr.find_all(["th", "td"], recursive=False)[i + 1:i + 2]
            crowded = num and bool(after) and "n" not in classes(after[0])  # a number, then a left-aligned column
            content = text(c)
            if i in longest and not head:  # shorter numbers get figure spaces in front, so the bars line up
                content = content.replace("&nbsp;&nbsp;", "&nbsp;&nbsp;" + "&#8199;" * (longest[i] - len(text_of(c))), 1)
            look = "th" if head else ("tdnum" if num else "td")
            align = ' style="text-align:right"' if num else ""
            cells.append(cell(f'<p class="{look}"{align}>{doc.anchors()}{content}</p>', tag=c.name,
                              bottom=INK if head else (NO if tr is body[-1] else RULE),
                              pad=("3pt 14pt 3pt 6pt" if crowded else "3pt 0pt 3pt 6pt") if num else "3pt 6pt 3pt 0pt",
                              width=widths[i],
                              align="right" if num else "left", valign="bottom" if head else "top"))
        rows.append(f"<tr>{''.join(cells)}</tr>")
    doc.table(rows)


def steps(el: Tag) -> None:
    """Steps numbered by a CSS counter -> rows: the number written out, the title, the text."""
    rows = []
    items = kids(el)
    for n, li in enumerate(items, 1):
        title, words = li.find("b", recursive=False), li.find("span", recursive=False)
        edge = RULE if n < len(items) else NO
        rows.append("<tr>"
                    + cell(f'<p class="fignum" style="text-align:right">{gen(str(n))}</p>', bottom=edge, pad="6pt 8pt 6pt 0pt", width=30)
                    + cell(f'<p class="tight"><b>{doc.anchors()}{text(title)}</b></p><p class="note">{text(words)}</p>',
                           bottom=edge, pad="6pt 0pt 6pt 0pt", width=TEXT_WIDTH - 30)
                    + "</tr>")
    doc.table(rows)


def drawing(svg: Tag) -> None:
    """An SVG drawing -> its screenshot from render.py; the description goes in the alt text."""
    shot = next(shots)
    if shot["file"] is None:
        raise ValueError(f"picture {shot['n']} was not taken: {shot.get('skipped')}")
    # as wide as its share of the artifact's content width, at most the text width
    share = shot["width"] / measure["content_width"] if measure.get("content_width") else 1.0
    doc.pic(img((MEASURE.parent / shot["file"]).read_bytes(), min(PIC_W, TEXT_WIDTH * share), alt=svg.get("aria-label", "")))


def block(el: Tag, nxt: Tag | None = None) -> bool:
    """Convert one element. Returns True when it also used up the element after it."""
    name, cls = el.name, classes(el)
    if name == "section":  # a wrapper: its id becomes a bookmark on its first block, and that block may start a page
        doc.note_id(el)
        doc.section()
        walk(el)
    elif name == "header":  # a wrapper
        walk(el)
    elif name == "h1":
        doc.note_id(el)
        doc.p(text(el), "doctitle")
    elif name in ("h2", "h3"):  # the artifact's h1 is the title; its h2 and h3 become Heading 1 and Heading 2
        doc.note_id(el)
        doc.heading(1 if name == "h2" else 2, text(el))
    elif name == "p" and ("eyebrow" in cls or "label" in cls):
        doc.p(text(el), "kicker")
    elif name == "p" and "lead" in cls:
        doc.p(text(el), "lead")
    elif name == "p" and "note" in cls:
        doc.p(text(el), "note")
    elif name == "p" and not cls:
        doc.p(text(el))
    elif name == "div" and "stats" in cls:
        stats(el)
    elif name == "nav":
        contents(el)
    elif name == "div" and "bars" in cls:
        bars(el)
    elif name == "div" and "stack" in cls:
        legend = nxt if nxt is not None and "legend" in classes(nxt) else None
        stack(el, legend)
        return legend is not None
    elif name == "table" and "data" in cls:
        data_table(el)
    elif name == "svg":
        drawing(el)
    elif name == "ol" and "steps" in cls:
        steps(el)
    elif name in ("ul", "ol"):
        doc.list_block(el, text, "sources" if "sources" in classes(el) else "")
    elif name == "button":
        pass  # interactive: left out, and named in check_text.py --skip
    else:
        raise ValueError(f"block: no rule for <{name} class={cls} id={el.get('id')}>")
    return False


def walk(parent: Tag) -> None:
    children = kids(parent)
    i = 0
    while i < len(children):
        used = block(children[i], children[i + 1] if i + 1 < len(children) else None)
        i += 2 if used else 1


soup = BeautifulSoup(SRC.read_text(encoding="utf-8"), "html.parser")
for root in soup.select("div.page"):  # the content root; every element under it goes through block()
    walk(root)

css = (base_css(ink=PAL["ink"], muted=PAL["muted"], accent=PAL["accent"])
       + "h2 { font-size: 12pt; margin: 12pt 0pt 5pt 0pt; }\nol.sources li { font-size: 9pt; }\n")
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(doc.page(soup.find("title").get_text(strip=True), css), encoding="utf-8")
print(f"wrote {OUT}: {len(doc.out)} blocks, {sum(f.count('<img ') for f in doc.out)} pictures")
