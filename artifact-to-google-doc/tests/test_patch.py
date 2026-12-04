"""docx_patch.py on minimal Word files shaped like Google's export."""
import zipfile
from pathlib import Path

from builders import NS, PICTURE, docx, page_and_hints, para, run, table
from gdoc_html import cell
from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def body_of(path: Path):
    return etree.fromstring(zipfile.ZipFile(path).read("word/document.xml")).find(f"{W}body")


def test_a_table_of_pictures_only_is_matched(tmp_path: Path) -> None:
    def build(doc) -> None:
        doc.p("Intro")
        doc.table(["<tr>" + cell(PICTURE) + cell(PICTURE) + "</tr>"])
        doc.p("After")

    hints = page_and_hints(tmp_path, "d1", build)
    src = docx(tmp_path / "d1.docx", para("Intro") + table(para(pic=True), para(pic=True)) + para() + para("After"))
    done = run("docx_patch.py", src, hints, tmp_path / "out.docx")
    assert done.returncode == 0, done.stderr
    assert "rows that stay whole: 1" in done.stdout


def test_a_page_can_start_with_a_table_of_pictures(tmp_path: Path) -> None:
    def build(doc) -> None:
        doc.p("Intro " * 80)
        doc.section()
        doc.table(["<tr>" + cell(PICTURE) + cell(PICTURE) + "</tr>"])
        doc.heading(2, "Next")

    hints = page_and_hints(tmp_path, "d1b", build)
    src = docx(tmp_path / "d1b.docx", para("Intro " * 80) + table(para(pic=True), para(pic=True)) + para() + para("Next"))
    done = run("docx_patch.py", src, hints, tmp_path / "out.docx")
    assert done.returncode == 0, done.stderr
    kinds = [etree.QName(el).localname for el in body_of(tmp_path / "out.docx")]
    assert kinds[:3] == ["p", "p", "tbl"]  # the break sits on an empty paragraph before the table
    breaker = list(body_of(tmp_path / "out.docx"))[1]
    assert breaker.find(f"{W}pPr").find(f"{W}pageBreakBefore") is not None


def test_long_ids_that_start_alike_get_their_own_bookmarks(tmp_path: Path) -> None:
    ids = ["what-changed-between-2023-and-2024-north", "what-changed-between-2023-and-2024-south"]

    def build(doc) -> None:
        doc.p(f'<a href="#{ids[0]}">North</a> <a href="#{ids[1]}">South</a>')
        for i in ids:
            doc.pending.append(i)
            doc.heading(2, i[-5:])

    hints = page_and_hints(tmp_path, "d2", build)
    src = docx(tmp_path / "d2.docx", "<w:p>" + para("North", link="a1")[5:-6] + para("South", link="a2")[5:-6] + "</w:p>"
               + para("north") + para("south"))
    done = run("docx_patch.py", src, hints, tmp_path / "out.docx")
    assert done.returncode == 0, done.stderr
    body = body_of(tmp_path / "out.docx")
    marks = {b.get(f"{W}name"): "".join(t.text for t in b.getparent().iter(f"{W}t")) for b in body.iter(f"{W}bookmarkStart")}
    anchors = [h.get(f"{W}anchor") for h in body.iter(f"{W}hyperlink")]
    assert len(set(anchors)) == 2 and all(len(a) <= 40 for a in anchors)
    assert [marks[a] for a in anchors] == ["north", "south"]


def test_a_break_before_a_spacer_or_past_the_end_is_refused(tmp_path: Path) -> None:
    def build(doc) -> None:
        doc.table(["<tr>" + cell("A") + "</tr>"])
        doc.p("After")

    hints = page_and_hints(tmp_path, "e", build)
    src = docx(tmp_path / "e.docx", table(para("A")) + para("After"))  # Google dropped the empty spacer
    spacer = run("docx_patch.py", src, hints, tmp_path / "out.docx", "--breaks", "1")
    assert spacer.returncode != 0 and "empty spacer" in spacer.stderr
    past = run("docx_patch.py", src, hints, tmp_path / "out.docx", "--breaks", "9")
    assert past.returncode != 0 and "blocks 0 to 2" in past.stderr


def test_list_number_size_goes_on_the_level_of_the_entries(tmp_path: Path) -> None:
    def build(doc) -> None:
        doc.emit("<ol><li>One<ol><li>Inner</li></ol></li></ol>")

    def entry(words: str, level: int, size: int) -> str:
        return (f'<w:p><w:pPr><w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="1"/></w:numPr></w:pPr>'
                f'<w:r><w:rPr><w:sz w:val="{size}"/></w:rPr><w:t>{words}</w:t></w:r></w:p>')

    hints = page_and_hints(tmp_path, "l", build)
    src = docx(tmp_path / "l.docx", entry("One", 0, 18) + entry("Inner", 1, 16))
    levels = "".join(f'<w:lvl w:ilvl="{n}"><w:rPr><w:sz w:val="22"/></w:rPr></w:lvl>' for n in (0, 1))
    with zipfile.ZipFile(src, "a") as z:
        z.writestr("word/numbering.xml", f'<w:numbering {NS}><w:abstractNum w:abstractNumId="7">{levels}</w:abstractNum>'
                                         '<w:num w:numId="1"><w:abstractNumId w:val="7"/></w:num></w:numbering>')
    done = run("docx_patch.py", src, hints, tmp_path / "out.docx")
    assert done.returncode == 0, done.stderr
    numbering = etree.fromstring(zipfile.ZipFile(tmp_path / "out.docx").read("word/numbering.xml"))
    assert [lvl.find(f"{W}rPr").find(f"{W}sz").get(f"{W}val") for lvl in numbering.iter(f"{W}lvl")] == ["18", "16"]
