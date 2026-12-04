"""Building blocks for the page that Google Drive converts into a Google Doc.

A converter written for one artifact imports this module, walks the artifact's HTML and emits
"Docs-friendly" HTML: headings, paragraphs, lists, tables with inline cell styles, PNG pictures.
Everything here is something Google's import was seen to keep (see references/google-import.md).

Reserved classes, read by hints.py to plan the pages:
    kicker, cap, when   a small label that belongs to what follows it
    pic                 a paragraph that holds one picture
    legend, note        a line that belongs to the table or picture before it
    gap                 an empty spacer paragraph after a table
    gen                 text the converter wrote out because the page draws it with CSS
and the attribute data-sec="1" on the first block of each top-level section.

Bookmarks: an element's id is kept as <a id="..."></a> in front of its text. Blocks: doc.note_id(el) before the
block is written. Running text: inline() does it for every element with an id. List entries keep their id.
"""
from __future__ import annotations

import base64
import html
import re
import struct
import zlib
from typing import Callable

from bs4 import NavigableString, Tag

TEXT_WIDTH = 468.0  # pt: the text width of the Doc Google makes from HTML (US Letter, 1 inch margins)
PX = 4  # image pixels per pt
NO = "0pt solid #ffffff"  # an invisible border: Google draws a grey one unless every side is set
MARK = "#fff2a8"  # the background of <mark>

Colour = tuple[int, int, int]


# ---------- colours ----------

def rgb(hexcode: str) -> Colour:
    """'#1f4aa8' -> (31, 74, 168)."""
    h = hexcode.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def to_hex(colour: Colour) -> str:
    return "#%02x%02x%02x" % colour


def mix(a: Colour, share: float, b: Colour) -> Colour:
    """CSS color-mix(in srgb, a share, b): share is 0..1."""
    return tuple(round(x * share + y * (1 - share)) for x, y in zip(a, b))  # type: ignore[return-value]


# ---------- pictures ----------

def png(width: int, height: int, spans: list[tuple[int, Colour]]) -> bytes:
    """A PNG of horizontal colour spans [(pixels, rgb), ...], the same on every row. No library needed."""
    line = b"".join(bytes(c) * n for n, c in spans)
    if len(line) != width * 3:
        raise ValueError(f"spans cover {len(line) // 3} px, the image is {width} px wide")
    raw = zlib.compress((b"\x00" + line) * height, 9)

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


def png_size(data: bytes) -> tuple[int, int]:
    """Pixel size of a PNG file, read from its header."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    return struct.unpack(">II", data[16:24])


def img(data: bytes, width_pt: float, height_pt: float | None = None, alt: str = "") -> str:
    """An <img> with the PNG inside it (data URI) and its size in pt. Height follows the picture when left out."""
    if height_pt is None:
        w, h = png_size(data)
        height_pt = width_pt * h / w
    uri = "data:image/png;base64," + base64.b64encode(data).decode()
    return (f'<img src="{uri}" alt="{html.escape(alt, quote=True)}" '
            f'style="width:{width_pt:.1f}pt;height:{height_pt:.1f}pt">')


def bar_img(share: float, colour: Colour, track: Colour, width_pt: float, height_pt: float, alt: str = "") -> str:
    """One bar: a filled part (share 0..1) on a pale track."""
    width = round(width_pt * PX)
    fill = min(width, max(2 * PX, round(width * share)))
    spans = [(fill, colour)] + ([(width - fill, track)] if width > fill else [])
    return img(png(width, max(1, round(height_pt * PX)), spans), width_pt, height_pt, alt)


def stack_img(parts: list[tuple[float, Colour]], width_pt: float, height_pt: float, alt: str = "") -> str:
    """A stacked bar: parts sized by their number, a thin white gap between them. A part of 0 is left out."""
    parts = [(n, colour) for n, colour in parts if n > 0]
    if not parts:
        raise ValueError("stack_img: no part above 0")
    width, gap, least = round(width_pt * PX), 2 * PX, 3 * PX
    room = width - gap * (len(parts) - 1)
    if room < least * len(parts):
        raise ValueError(f"stack_img: {len(parts)} parts do not fit in {width_pt} pt")
    total = sum(n for n, _ in parts)
    sizes = [max(least, round(room * n / total)) for n, _ in parts]
    sizes[sizes.index(max(sizes))] += room - sum(sizes)  # rounding goes to the largest part
    spans: list[tuple[int, Colour]] = []
    for i, (size, (_, colour)) in enumerate(zip(sizes, parts)):
        if i:
            spans.append((gap, (255, 255, 255)))
        spans.append((size, colour))
    return img(png(width, round(height_pt * PX), spans), width_pt, height_pt, alt)


# ---------- reading the artifact ----------

def esc(text: str) -> str:
    return html.escape(text, quote=False)


def classes(el: Tag) -> list[str]:
    return el.get("class") or []


def kids(el: Tag) -> list[Tag]:
    """Child elements, without the text between them."""
    return [c for c in el.children if isinstance(c, Tag)]


def text_of(el: Tag) -> str:
    return " ".join(el.get_text(" ", strip=True).split())


def style_of(el: Tag) -> dict[str, str]:
    """The element's inline style as a dict."""
    out: dict[str, str] = {}
    for part in (el.get("style") or "").split(";"):
        if ":" in part:
            key, value = part.split(":", 1)
            out[key.strip()] = value.strip()
    return out


def gen(text: str) -> str:
    """Text the page draws with CSS (a counter, an arrow, a colour square), written out for the Doc.
    check_text.py lists these and leaves them out of the comparison with the artifact."""
    return f'<span class="gen">{text}</span>'


Handler = Callable[[Tag], str]


def inline(node: Tag, handlers: dict[str, Handler] | None = None, *, skip: tuple[str, ...] = (),
           drop: tuple[str, ...] = ("vh", "sr-only", "visually-hidden")) -> str:
    """Inline HTML for a node's children, strict: an element it does not know stops the conversion.

    handlers: your own rules, keyed "tag.class" or "tag"; each gets the child and returns HTML.
    skip:     child tags the caller handles itself.
    drop:     classes shown to screen readers only; their text is left out.

    Known without a rule: b strong a sup sub br code kbd samp small abbr time cite mark q, and em i span when
    they carry no class. An id on any element is kept as a bookmark in front of it (a rule need not write it).
    """
    handlers = handlers or {}
    parts: list[str] = []
    for child in node.children:
        if isinstance(child, NavigableString):
            if type(child) is NavigableString:  # a comment or a declaration is not text
                parts.append(esc(str(child)))
            continue
        name, cls = child.name, classes(child)
        if name in skip or set(cls) & set(drop):
            continue
        # two source numbers side by side read as one number in a Doc: a thin space between them
        if name == "sup" and isinstance(child.previous_sibling, Tag) and child.previous_sibling.name == "sup":
            parts.append("<sup>&#8201;</sup>")
        if child.get("id"):
            parts.append(f'<a id="{html.escape(child["id"], quote=True)}"></a>')
        own = next((handlers[key] for key in [f"{name}.{c}" for c in cls] + [name] if key in handlers), None)
        if own is not None:
            parts.append(own(child))
            continue
        if name == "br":
            parts.append("<br>")
            continue
        known = name in ("b", "strong", "a", "sup", "sub", "code", "kbd", "samp", "small", "abbr", "time", "cite", "mark", "q")
        if not known and not (name in ("em", "i", "span") and not cls):
            raise ValueError(f"inline: no rule for <{name} class={cls}> inside <{node.name}>: {str(child)[:120]}")
        inner = inline(child, handlers, drop=drop)
        if name in ("b", "strong"):
            parts.append(f"<b>{inner}</b>")
        elif name in ("em", "i", "cite"):
            parts.append(f"<i>{inner}</i>")
        elif name == "a" and child.get("href") is not None:
            look = ' class="ref"' if child.find_parent("sup") is not None else ""
            parts.append(f'<a href="{html.escape(child["href"], quote=True)}"{look}>{inner}</a>')
        elif name in ("sup", "sub"):
            parts.append(f"<{name}>{inner}</{name}>")
        elif name in ("code", "kbd", "samp"):
            parts.append(f'<span class="code">{inner}</span>')
        elif name == "small":
            parts.append(f'<span class="sm">{inner}</span>')
        elif name == "mark":
            parts.append(f'<span style="background-color:{MARK}">{inner}</span>')
        elif name == "q":  # the browser draws the quotation marks
            parts.append(gen("&ldquo;") + inner + gen("&rdquo;"))
        else:  # abbr, time, a plain span, an <a> without an address: the words alone
            parts.append(inner)
    return "".join(parts)


def html_list(el: Tag, text: Callable[..., str], cls: str = "") -> str:
    """A ul or ol as HTML, the lists inside its entries included. text(li, skip=("ul", "ol")) gives one entry's
    own inline HTML. Entries keep their id (a bookmark)."""
    items = []
    for li in kids(el):
        if li.name != "li":
            raise ValueError(f"html_list: <{li.name}> directly inside <{el.name}>")
        mark = f' id="{html.escape(li["id"], quote=True)}"' if li.get("id") else ""
        nested = "".join(html_list(sub, text) for sub in li.find_all(["ul", "ol"], recursive=False))
        items.append(f"<li{mark}>{text(li, skip=('ul', 'ol')).strip()}{nested}</li>")
    look = f' class="{cls}"' if cls else ""
    return f"<{el.name}{look}>{''.join(items)}</{el.name}>"


# ---------- writing the page ----------

def cell(content: str, *, tag: str = "td", top: str = NO, bottom: str = NO, left: str = NO, right: str = NO,
         pad: str = "3pt 6pt 3pt 0pt", width: float | None = None, align: str | None = None,
         bg: str | None = None, valign: str = "top") -> str:
    """A table cell. Every border side is set, because Google draws a grey border on any side left out."""
    parts = [f"border-top:{top}", f"border-bottom:{bottom}", f"border-left:{left}", f"border-right:{right}",
             f"padding:{pad}", f"vertical-align:{valign}"]
    if width is not None:
        parts.append(f"width:{width:.1f}pt")
    if align:
        parts.append(f"text-align:{align}")
    if bg:
        parts.append(f"background-color:{bg}")
    return f'<{tag} style="{";".join(parts)}">{content}</{tag}>'


def spread(measured: list[float], total: float = TEXT_WIDTH) -> list[float]:
    """Column widths in pt, in the proportions the browser gave the columns."""
    return [total * c / sum(measured) for c in measured]


class Doc:
    """Collects the page's blocks, and the bookmarks waiting for the next piece of text."""

    def __init__(self) -> None:
        self.out: list[str] = []
        self.pending: list[str] = []
        self._section = False

    # bookmarks: an element's id is kept until the next text or picture is written, and placed in front of it
    def note_id(self, el: Tag) -> None:
        if el.get("id"):
            self.pending.append(el["id"])

    def anchors(self) -> str:
        marks = "".join(f'<a id="{i}"></a>' for i in self.pending)
        self.pending = []
        return marks

    def section(self) -> None:
        """The next block starts a top-level section (a candidate for a new page)."""
        self._section = True

    def emit(self, fragment: str) -> None:
        if self._section:
            fragment = re.sub(r"^<(\w+)", r'<\1 data-sec="1"', fragment, count=1)
            self._section = False
        self.out.append(fragment)

    # ready-made blocks
    def p(self, inner: str, cls: str = "") -> None:
        attr = f' class="{cls}"' if cls else ""
        self.emit(f"<p{attr}>{self.anchors()}{inner}</p>")

    def heading(self, level: int, inner: str) -> None:
        self.emit(f"<h{level}>{self.anchors()}{inner}</h{level}>")

    def pic(self, picture: str) -> None:
        """A picture on a line of its own (a chart, a diagram)."""
        self.emit(f'<p class="pic">{self.anchors()}{picture}</p>')

    def legend(self, items: list[tuple[Colour, str]]) -> None:
        """The key of a chart: a colour square and its words, per item."""
        squares = [f'<span style="color:{to_hex(c)}">{gen("&#9632;")}</span>&nbsp;{words}' for c, words in items]
        self.emit(f'<p class="legend">{self.anchors()}{" &nbsp;&nbsp; ".join(squares)}</p>')

    def table(self, rows: list[str], width: float = TEXT_WIDTH) -> None:
        """rows: '<tr>...</tr>' strings made with cell(). A small empty paragraph follows, as the gap below.
        A bookmark that is waiting goes to the start of the first cell."""
        rows = list(rows)
        if self.pending:
            marks = self.anchors()
            rows[0], placed = re.subn(r"(<t[dh]\b[^>]*>(?:\s*<p\b[^>]*>)?)", lambda m: m.group(1) + marks, rows[0], count=1)
            if not placed:
                raise ValueError("table: no cell in the first row to hold the waiting bookmark")
        self.emit(f'<table style="border-collapse:collapse;width:{width:.1f}pt">{"".join(rows)}</table>')
        self.emit('<p class="gap"></p>')

    def list_block(self, el: Tag, text: Callable[..., str], cls: str = "") -> None:
        """A ul or ol of the artifact, nested lists included (see html_list). A waiting bookmark goes to the first entry."""
        out = html_list(el, text, cls)
        if self.pending:
            marks = self.anchors()
            out = re.sub(r"(<li\b[^>]*>)", lambda m: m.group(1) + marks, out, count=1)
        self.emit(out)

    def page(self, title: str, css: str) -> str:
        if self.pending:
            raise ValueError(f"bookmarks with no text after them: {self.pending}")
        return (f'<!doctype html><html><head><meta charset="utf-8"><title>{esc(title)}</title><style>{css}</style></head>'
                f'<body>{"".join(self.out)}</body></html>')


def base_css(*, ink: str = "#16202e", muted: str = "#5b667a", accent: str = "#1d5fa8", date: str = "#b45309") -> str:
    """The styles the blocks above rely on. Only properties Google's import keeps. Add your own classes after it."""
    return f"""
body {{ font-family: Arial; font-size: 10.5pt; line-height: 1.4; color: {ink}; }}
p {{ margin: 0pt 0pt 7pt 0pt; line-height: 1.4; orphans: 2; widows: 2; }}
li {{ margin: 0pt 0pt 4pt 0pt; line-height: 1.4; orphans: 2; widows: 2; }}
h1 {{ font-size: 20pt; font-weight: bold; color: {ink}; margin: 22pt 0pt 7pt 0pt; line-height: 1.15; }}
h2 {{ font-size: 15pt; font-weight: bold; color: {ink}; margin: 16pt 0pt 7pt 0pt; line-height: 1.2; }}
h3 {{ font-size: 11.5pt; font-weight: bold; color: {ink}; margin: 12pt 0pt 5pt 0pt; line-height: 1.25; }}
h4 {{ font-size: 9.5pt; font-weight: bold; color: {accent}; margin: 10pt 0pt 4pt 0pt; }}
h1, h2, h3, h4 {{ page-break-after: avoid; page-break-inside: avoid; orphans: 2; widows: 2; }}
h1.lab, h2.lab {{ margin-top: 0pt; }}
.doctitle {{ font-size: 25pt; font-weight: bold; line-height: 1.1; margin: 0pt 0pt 10pt 0pt; }}
.lead {{ font-size: 13pt; line-height: 1.4; margin: 0pt 0pt 12pt 0pt; }}
.kicker {{ font-size: 8.5pt; font-weight: bold; color: {accent}; margin: 16pt 0pt 2pt 0pt; page-break-after: avoid; }}
.when {{ font-size: 9pt; font-weight: bold; color: {date}; page-break-after: avoid; }}
.cap {{ font-size: 8.5pt; font-weight: bold; color: {muted}; margin: 6pt 0pt 3pt 0pt; page-break-after: avoid; }}
.note {{ font-size: 9pt; color: {muted}; line-height: 1.4; }}
.sm {{ font-size: 9pt; color: {muted}; }}
.tight {{ margin: 0pt; line-height: 1.35; }}
.gap {{ margin: 0pt; font-size: 5pt; line-height: 1; }}
.pic {{ margin: 2pt 0pt 4pt 0pt; line-height: 1; }}
.legend {{ font-size: 9.5pt; margin: 0pt 0pt 6pt 0pt; }}
.code {{ font-family: 'Courier New'; font-size: 9pt; }}
.th {{ font-size: 8pt; font-weight: bold; color: {muted}; margin: 0pt; line-height: 1.3; }}
.td {{ font-size: 9.5pt; margin: 0pt; line-height: 1.35; }}
.tdnum {{ font-size: 9.5pt; margin: 0pt; line-height: 1.35; text-align: right; }}
.fignum {{ font-size: 19pt; font-weight: bold; margin: 0pt 0pt 2pt 0pt; line-height: 1.1; }}
.figcap {{ font-size: 8.5pt; color: {muted}; margin: 0pt; line-height: 1.3; }}
.val {{ font-size: 9.5pt; font-weight: bold; margin: 0pt; }}
.toc {{ font-size: 9pt; margin: 0pt 0pt 2pt 0pt; line-height: 1.3; }}
a.ref {{ text-decoration: none; color: {accent}; }}
a.plain {{ text-decoration: none; color: {accent}; }}
"""
