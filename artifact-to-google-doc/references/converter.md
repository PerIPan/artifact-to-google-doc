# Writing the converter

One converter per artifact, written with `scripts/gdoc_html.py`. Start from `example/convert_sample.py`: copy it,
keep its frame (`block()`, `walk()`, the strict `else: raise`), replace its component functions with the artifact's.

## Frame

```python
doc = Doc()
for root in soup.select("main"):   # the artifact's content root; when several elements match, every one in turn
    walk(root)                     # block(el) per child; unknown element -> ValueError
OUT.write_text(doc.page(title, base_css(...) + own_css))

def block(el, nxt=None):
    if el.name == "section":       # a wrapper is a rule like any other
        doc.note_id(el)            # the section's id becomes a bookmark on its first block
        doc.section()              # that block may start a new page
        walk(el)
    elif ...
    else:
        raise ValueError(...)
```

- `block(el)` has one branch per `tag.class` that `skeleton.py` printed, wrappers (`section`, `header`, a plain
  `div`) included. The last branch raises. Nothing under the root is reached any other way.
- `inline(el, RULES)` converts running text. It knows `b strong a sup sub br code kbd samp small abbr time cite
  mark q`, and `em i span` without a class; everything else needs an entry in `RULES` (`{"span.badge": fn}`) or
  raises. Never catch that error: add the rule. HTML comments are left out.
- Headings: the artifact's `h1` is the title (`doc.p(text, "doctitle")`); its `h2`, `h3` become
  `doc.heading(1, text)`, `doc.heading(2, text)`. Keep the levels consecutive: the Doc's outline is built from them.
- Lists: `doc.list_block(el, text)`. Lists inside an entry are kept. `text` is the converter's own wrapper around
  `inline()`; it must pass `skip=` on.

## Bookmarks

`skeleton.py` prints the ids that links point at. Each one must arrive as a bookmark, exactly once.

- An id on a block (`section`, `h2`, `table`, `figure`): `doc.note_id(el)`. It waits for the next block written
  with `doc.p`, `doc.heading`, `doc.pic`, `doc.legend`, `doc.table` (start of its first cell) or `doc.list_block`
  (its first entry).
- An id inside running text (`<sup id="r1">`, a footnote's back-link target): `inline()` keeps it. An id on an
  `li`: `doc.list_block` keeps it.
- A fragment written with `doc.emit()` gets no waiting bookmark: put `doc.anchors()` into it yourself.
- `#top`: no element holds that id. `doc.pending.append("top")` before the first block.
- A bare `#` (a link used as a button): leave the element out, and name it in `check_text.py --skip`.
- `doc.page()` raises when a bookmark is still waiting; `check_text.py` fails on a link without its bookmark and on
  a bookmark written twice.

## Component patterns

| In the artifact | In the Doc | With |
|---|---|---|
| Grid or flex row of figures, cards, steps | One table row, or one row per item; rules as cell borders | `cell()`, `doc.table()` |
| Panels side by side | Stacked, in reading order | plain blocks |
| CSS bar chart (`width: 62%`) | Table: label, value, bar picture | `bar_img()` |
| Stacked bar or share strip, with legend | Picture, then a line of colour squares | `stack_img()`, `doc.pic()`, `doc.legend()` |
| Small bar inside a table cell | Picture before the number; shorter numbers padded with figure spaces (`&#8199;`) so bars line up | `bar_img()` in an inline rule |
| Data table | Same table; column widths in the browser's proportions; header cells as `th` (a header row is one where every cell is a `th`) | `spread(measure["tables"][n]["cols"])` |
| Number column followed by a text column | Right padding on the number cell, or the two run together | `cell(..., pad="3pt 14pt 3pt 6pt")` |
| `<svg>`, `<canvas>`, `<img>`, any drawing | Screenshot from `render.py --shot <selector>`; the drawing's description as alt text | `img(bytes, width, alt=...)`, `doc.pic()` |
| CSS counter, `::before` label, arrow, bullet square | The text written out | `gen("1")` |
| `<q>` | The quotation marks the browser draws, written out | `inline()` does it |
| Sticky nav, contents links | One line of links, a `gen("&middot;")` between them | `doc.p(..., "toc")` |
| Uppercase eyebrow above a heading | Small bold coloured line, words as in the HTML | `doc.p(text, "kicker")` |
| Screen-reader-only text (`.vh`, `.sr-only`, `.visually-hidden`) | Left out, by `inline()` and by `check_text.py` | another class name: `inline(drop=("vh", "sr-only", "visually-hidden", "<the class>"))` (the list replaces the default) and `check_text.py --skip` |
| Accordions, `<details>` | Every panel in turn, its label as a heading or `cap` | plain blocks (`render.py` opens every `<details>`) |
| Tabs | Every panel in turn. The strip of tab buttons is left out; each label is written above its panel | `gen(label)` in a heading; strip in `--skip`; `render.py --css` shows hidden panels |
| Buttons, inputs, copy-to-clipboard, theme switches | Left out, and named in the report | `check_text.py --skip "button.print"` |

Charts drawn by a script (Chart.js, D3, Recharts): `render.py --dump` writes the page as the browser built it;
convert from `rendered.html`, and take each chart as a screenshot with its numbers in a table beside it when the
artifact shows them.

## Reserved classes

`hints.py` plans the pages from these. Use them for what they mean, nothing else.

| Class | Meaning | Emitted by |
|---|---|---|
| `kicker`, `cap`, `when` | A small label that belongs to what follows | `doc.p(text, "kicker")` |
| `pic` | A paragraph holding one picture | `doc.pic()` |
| `legend` | The key of the picture before it | `doc.legend()` |
| `note` | A note that belongs to the table or picture before it (up to 450 characters) | `doc.p(text, "note")` |
| `gap` | Empty spacer after a table | `doc.table()` adds it |
| `gen` | Text written out for CSS-drawn content; left out of the text check | `gen()` |
| `data-sec="1"` | First block of a top-level section | `doc.section()` |

A heading, `kicker`, `cap` or `when` directly before a table or picture stays on its page; so do a `legend` and a short
`note` directly after it. Put them in that order.

## Sizes and colours

- Text width is `TEXT_WIDTH` (468 pt). Tables: cell widths sum to it. Full-width pictures: `TEXT_WIDTH - 4`.
- A drawing keeps its share of the artifact's width: `TEXT_WIDTH * shot["width"] / measure["content_width"]`, at
  most `TEXT_WIDTH - 4`. `content_width` is the width of `render.py --root` (default `body`): always pass the
  content root, or every drawing comes out too small.
- A shot with `"file": null` had no size in the browser (a hidden panel): show it with `render.py --css`.
- Sizes in pt. Body 10.5, table text 9.5, notes 9, table heads 8: `base_css()` has them.
- Colours: copy the artifact's own values (its `:root` variables) into `base_css(ink=..., muted=..., accent=...)`
  and the pictures. `mix()` resolves `color-mix()`.
- Fonts: Arial (Courier New for code). Web fonts do not arrive.
- A picture taller than about 600 pt does not fit a page with its heading: scale it down.
- A column of code names (`<code>`) wraps mid-word unless it is wide enough: longest name × 5.4 pt + 12.

## Sections and pages

Each `doc.section()` block starts a new page. Call it for the artifact's top-level sections. Two cases share a page
instead: a title and a few lines above the first section (under 300 characters, no table, no picture) stay with that
section, and so does any section that short with the one after it (`hints.py --opener-max` moves the limit). When
several sections fit one page each time (a short memo), call it only for the major parts, or not at all: a page per
80 words is worse than none.

## The gate

`check_text.py <artifact> <converted> --root <selector>` must print `RESULT: pass` before anything is uploaded:
text identical and in order, links equal, no link without its bookmark, no bookmark twice. When `--root` matches
several elements, all are compared, in page order. Read its "written out" line: every entry is something the
artifact draws with CSS. Read its "left out by --skip" lines: every entry is a control, never content. A word that
is in the artifact's HTML is never typed into the converter.
