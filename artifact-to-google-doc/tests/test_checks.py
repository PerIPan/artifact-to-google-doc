"""check_text.py and hints.py on small hand-made pages."""
import json
from pathlib import Path

from builders import PICTURE, page_and_hints, run
from gdoc_html import cell

ARTIFACT = """<html><body>
<div class="page"><h1>Report</h1><p>Page one text.</p></div>
<div class="page"><h1>Findings</h1><p>Page two text that must not be lost.</p><svg><text>drawn words</text></svg></div>
</body></html>"""
ONE = "<html><body><h1>Report</h1><p>Page one text.</p></body></html>"
BOTH = ONE.replace("</body>", "<h1>Findings</h1><p>Page two text that must not be lost.</p></body>")


def write(folder: Path, name: str, text: str) -> Path:
    (folder / name).write_text(text, encoding="utf-8")
    return folder / name


def test_check_text_compares_every_element_the_root_matches(tmp_path: Path) -> None:
    art = write(tmp_path, "art.html", ARTIFACT)
    lost = run("check_text.py", art, write(tmp_path, "one.html", ONE), "--root", "div.page")
    assert lost.returncode == 1
    assert "matches 2 elements" in lost.stdout and "Pagetwotext" in lost.stdout
    kept = run("check_text.py", art, write(tmp_path, "both.html", BOTH), "--root", "div.page")
    assert kept.returncode == 0, kept.stdout


def test_check_text_stops_when_the_root_matches_nothing(tmp_path: Path) -> None:
    done = run("check_text.py", write(tmp_path, "art.html", ARTIFACT), write(tmp_path, "both.html", BOTH), "--root", "main")
    assert done.returncode == 2
    assert "matches nothing" in done.stdout


def test_check_text_skip_adds_to_the_built_in_list(tmp_path: Path) -> None:
    art = write(tmp_path, "art.html", ARTIFACT.replace("<h1>Report</h1>", '<button class="copy">Copy</button><h1>Report</h1>'))
    done = run("check_text.py", art, write(tmp_path, "both.html", BOTH), "--root", "div.page", "--skip", "button.copy")
    assert done.returncode == 0, done.stdout  # the words inside the svg are still left out
    assert "left out by --skip 'button.copy': 1 elements, 4 characters (Copy)" in done.stdout


def test_check_text_fails_on_a_bookmark_written_twice(tmp_path: Path) -> None:
    art = write(tmp_path, "art.html", '<html><body><p id="a">One <a href="#a">up</a></p></body></html>')
    page = write(tmp_path, "page.html", '<html><body><p><a id="a"></a><a id="a"></a>One <a href="#a">up</a></p></body></html>')
    done = run("check_text.py", art, page)
    assert done.returncode == 1
    assert "bookmarks written twice: ['a']" in done.stdout
    again = run("hints.py", page, tmp_path / "hints.json")
    assert again.returncode != 0 and "written twice" in again.stderr


def blocks_of(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_hints_header_row_needs_every_cell_of_the_first_row_to_be_a_heading(tmp_path: Path) -> None:
    def row_headers(doc) -> None:
        doc.table([f"<tr>{cell(f'Line {n}', tag='th')}{cell(str(n * 10))}</tr>" for n in (1, 2, 3)])

    def header_row(doc) -> None:
        doc.table(["<tr>" + cell("Name", tag="th") + cell("Value", tag="th") + "</tr>", "<tr>" + cell("a") + cell("1") + "</tr>"])

    assert blocks_of(page_and_hints(tmp_path, "rows", row_headers))["headers"] == []
    with_head = blocks_of(page_and_hints(tmp_path, "head", header_row))
    assert with_head["headers"] == [0] and with_head["blocks"][0]["head_len"] == len("NameValue")


def test_hints_record_the_size_of_a_picture_block(tmp_path: Path) -> None:
    def build(doc) -> None:
        doc.p("Intro")
        doc.pic(PICTURE)
        doc.table(["<tr>" + cell(PICTURE) + cell(PICTURE) + "</tr>"])

    blocks = blocks_of(page_and_hints(tmp_path, "pics", build))["blocks"]
    assert [(b["kind"], b["imgs"]) for b in blocks[:3]] == [("text", []), ("pic", [[400.0, 300.0]]), ("table", [[400.0, 300.0]] * 2)]


def test_hints_start_no_page_after_a_short_opening(tmp_path: Path) -> None:
    def short(doc) -> None:
        doc.p("Title", "doctitle")
        doc.p("One line under the title.", "lead")
        doc.section()
        doc.heading(1, "First part")
        doc.p("Body " * 80)
        doc.section()
        doc.heading(1, "Second part")
        doc.p("Body " * 80)

    def long(doc) -> None:
        doc.p("Title", "doctitle")
        doc.p("A summary that fills the first page on its own. " * 8, "lead")
        doc.section()
        doc.heading(1, "First part")
        doc.p("Body " * 80)

    assert blocks_of(page_and_hints(tmp_path, "short", short))["breaks"] == [4]  # not before "First part"
    assert blocks_of(page_and_hints(tmp_path, "long", long))["breaks"] == [2]


def test_hints_keep_heading_picture_legend_and_note_as_one_run(tmp_path: Path) -> None:
    def build(doc) -> None:
        doc.p("Intro")
        doc.heading(3, "Chart")
        doc.pic(PICTURE)
        doc.emit('<p class="legend">Riders per day</p>')
        doc.p("Counted at the door.", "note")
        doc.p("A note far too long to travel with the chart. " * 14, "note")  # over 450 characters
        doc.p("After")

    assert blocks_of(page_and_hints(tmp_path, "run", build))["groups"] == [[1, 4]]
