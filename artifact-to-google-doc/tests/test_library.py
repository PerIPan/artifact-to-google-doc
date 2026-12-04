"""The helper library: pictures, strict inline conversion, cells, the block collector."""
import base64
import re
import sys
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import gdoc_html as g  # noqa: E402


def node(markup: str):
    return BeautifulSoup(f"<p>{markup}</p>", "html.parser").p


def picture_bytes(tag: str) -> bytes:
    return base64.b64decode(re.search(r"base64,([^\"]+)", tag).group(1))


def test_png_is_a_png_of_the_stated_size() -> None:
    data = g.png(10, 4, [(6, (255, 0, 0)), (4, (0, 0, 255))])
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert g.png_size(data) == (10, 4)


def test_png_refuses_spans_that_do_not_fill_the_width() -> None:
    with pytest.raises(ValueError, match="spans cover 6 px"):
        g.png(10, 4, [(6, (255, 0, 0))])


def test_bar_img_has_the_size_in_pt_and_the_alt_text() -> None:
    tag = g.bar_img(0.5, (0, 0, 0), (200, 200, 200), 100, 8, 'Mill "Bridge": 412')
    assert "width:100.0pt;height:8.0pt" in tag
    assert 'alt="Mill &quot;Bridge&quot;: 412"' in tag
    assert g.png_size(picture_bytes(tag)) == (100 * g.PX, 8 * g.PX)


def test_bar_img_keeps_a_sliver_for_a_tiny_share_and_never_overflows() -> None:
    assert g.png_size(picture_bytes(g.bar_img(0.0001, (0, 0, 0), (9, 9, 9), 50, 4)))[0] == 50 * g.PX
    assert g.png_size(picture_bytes(g.bar_img(1.7, (0, 0, 0), (9, 9, 9), 50, 4)))[0] == 50 * g.PX


def test_stack_img_fills_the_width_exactly() -> None:
    tag = g.stack_img([(58, (1, 1, 1)), (27, (2, 2, 2)), (15, (3, 3, 3))], 464, 12)
    assert g.png_size(picture_bytes(tag)) == (464 * g.PX, 12 * g.PX)


def test_img_takes_its_height_from_the_picture() -> None:
    assert "width:100.0pt;height:50.0pt" in g.img(g.png(40, 20, [(40, (0, 0, 0))]), 100)


def test_inline_keeps_marks_links_and_code() -> None:
    out = g.inline(node('a <b>bold</b> <em>word</em> <a href="#s1">link</a> <code>x_1</code><br>end'))
    assert out == 'a <b>bold</b> <i>word</i> <a href="#s1">link</a> <span class="code">x_1</span><br>end'


def test_inline_stops_on_an_element_it_does_not_know() -> None:
    with pytest.raises(ValueError, match="no rule for <span class=\\['badge'\\]>"):
        g.inline(node('text <span class="badge">new</span>'))


def test_inline_uses_the_callers_rule_first() -> None:
    assert g.inline(node('<span class="badge">new</span>'), {"span.badge": lambda el: f"[{el.get_text()}]"}) == "[new]"


def test_inline_leaves_out_screen_reader_text_and_skipped_tags() -> None:
    assert g.inline(node('<span class="vh">hidden </span>seen<i></i>'), skip=("i",)) == "seen"


def test_inline_parts_two_source_numbers() -> None:
    out = g.inline(node('x<sup><a href="#s2">2</a></sup><sup><a href="#s3">3</a></sup>'))
    assert out.count("<sup>&#8201;</sup>") == 1
    assert 'class="ref"' in out


def test_inline_escapes_text() -> None:
    assert g.inline(node("a &lt; b &amp; c")) == "a &lt; b &amp; c"


def test_cell_sets_every_border_side() -> None:
    tag = g.cell("x", bottom="0.75pt solid #000000")
    for side in ("top", "left", "right"):
        assert f"border-{side}:{g.NO}" in tag
    assert "border-bottom:0.75pt solid #000000" in tag


def test_spread_keeps_proportions_and_the_total() -> None:
    widths = g.spread([100, 300])
    assert widths == [117.0, 351.0]
    assert sum(widths) == g.TEXT_WIDTH


def test_doc_marks_the_first_block_of_a_section_and_places_bookmarks() -> None:
    doc = g.Doc()
    doc.p("intro")
    doc.section()
    doc.pending.append("part1")
    doc.heading(1, "Part 1")
    doc.p("text")
    assert doc.out[0] == "<p>intro</p>"
    assert doc.out[1] == '<h1 data-sec="1"><a id="part1"></a>Part 1</h1>'
    assert "data-sec" not in doc.out[2]


def test_doc_table_is_followed_by_a_gap() -> None:
    doc = g.Doc()
    doc.table(["<tr>" + g.cell("x") + "</tr>"])
    assert doc.out[0].startswith('<table style="border-collapse:collapse;width:468.0pt">')
    assert doc.out[1] == '<p class="gap"></p>'


def test_doc_page_refuses_a_bookmark_with_no_text_after_it() -> None:
    doc = g.Doc()
    doc.p("text")
    doc.pending.append("lost")
    with pytest.raises(ValueError, match="lost"):
        doc.page("t", "")


def test_gen_marks_written_out_text() -> None:
    assert g.gen("1") == '<span class="gen">1</span>'


def test_colours() -> None:
    assert g.rgb("#1d5fa8") == (29, 95, 168)
    assert g.rgb("#fff") == (255, 255, 255)
    assert g.to_hex((29, 95, 168)) == "#1d5fa8"
    assert g.mix((0, 0, 0), 0.25, (255, 255, 255)) == (191, 191, 191)


def test_inline_keeps_an_id_in_running_text_as_a_bookmark() -> None:
    out = g.inline(node('night<sup id="r1"><a href="#s1">1</a></sup>.'))
    assert out == 'night<a id="r1"></a><sup><a href="#s1" class="ref">1</a></sup>.'


def test_inline_takes_an_anchor_without_address() -> None:
    assert g.inline(node('See note<a id="fn1"></a> here')) == 'See note<a id="fn1"></a> here'


def test_inline_leaves_out_html_comments() -> None:
    assert g.inline(node("Sales <!-- TODO check figure --> rose")) == "Sales  rose"


def test_inline_knows_the_common_text_tags() -> None:
    out = g.inline(node('<abbr title="millimetres">mm</abbr> <time datetime="2026-01-02">2 January</time> '
                        "<mark>hot</mark> <kbd>Ctrl</kbd> <q>so it goes</q> <cite>Review</cite>"))
    assert out == ('mm 2 January <span style="background-color:#fff2a8">hot</span> <span class="code">Ctrl</span> '
                   '<span class="gen">&ldquo;</span>so it goes<span class="gen">&rdquo;</span> <i>Review</i>')


def test_inline_still_refuses_a_classed_span_and_an_unknown_tag() -> None:
    with pytest.raises(ValueError, match="no rule for <i class="):
        g.inline(node('<i class="icon"></i>'))
    with pytest.raises(ValueError, match="no rule for <u"):
        g.inline(node("<u>x</u>"))


def test_html_list_keeps_nested_lists_and_ids() -> None:
    el = BeautifulSoup('<ul><li id="a">One<ul><li>Inner <b>bold</b></li></ul></li><li>Two</li></ul>', "html.parser").ul
    out = g.html_list(el, lambda li, **kw: g.inline(li, **kw))
    assert out == '<ul><li id="a">One<ul><li>Inner <b>bold</b></li></ul></li><li>Two</li></ul>'


def test_doc_table_puts_a_waiting_bookmark_in_its_first_cell() -> None:
    doc = g.Doc()
    doc.section()
    doc.pending.append("data")
    doc.table(["<tr>" + g.cell('<p class="td">A</p>') + g.cell("B") + "</tr>"])
    doc.p("After")
    assert '<p class="td"><a id="data"></a>A</p>' in doc.out[0]
    assert doc.out[0].startswith('<table data-sec="1"')
    assert doc.out[2] == "<p>After</p>"


def test_doc_list_block_puts_a_waiting_bookmark_in_its_first_entry() -> None:
    doc = g.Doc()
    doc.pending.append("steps")
    doc.list_block(BeautifulSoup("<ol><li>One</li><li>Two</li></ol>", "html.parser").ol, lambda li, **kw: g.inline(li, **kw))
    assert doc.out == ['<ol><li><a id="steps"></a>One</li><li>Two</li></ol>']


def test_stack_img_leaves_out_a_part_of_zero_and_refuses_nothing() -> None:
    with_zero = picture_bytes(g.stack_img([(60, (1, 1, 1)), (40, (2, 2, 2)), (0, (3, 3, 3))], 100, 6))
    without = picture_bytes(g.stack_img([(60, (1, 1, 1)), (40, (2, 2, 2))], 100, 6))
    assert with_zero == without
    with pytest.raises(ValueError, match="no part above 0"):
        g.stack_img([(0, (1, 1, 1))], 100, 6)
    with pytest.raises(ValueError, match="do not fit"):
        g.stack_img([(1, (1, 1, 1))] * 6, 12, 6)
