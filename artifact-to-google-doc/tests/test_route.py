"""The route on the sample artifact, offline: the fixtures are Google's own exports of the sample (see README).

Regenerating a fixture needs the Drive route: when the sample or its converter changes the text, the Word file
no longer matches and these tests say so.
"""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from lxml import etree

SKILL = Path(__file__).resolve().parent.parent
SCRIPTS, EXAMPLE, FIX = SKILL / "scripts", SKILL / "example", SKILL / "tests" / "fixtures"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def run(script: Path, *args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True, check=False)


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The converted sample page and its hints, in a temporary folder."""
    out = tmp_path_factory.mktemp("build")
    done = run(EXAMPLE / "convert_sample.py", EXAMPLE / "sample-artifact.html", FIX / "measure.json", out / "converted.html")
    assert done.returncode == 0, done.stderr
    done = run(SCRIPTS / "hints.py", out / "converted.html", out / "hints.json")
    assert done.returncode == 0, done.stderr
    return out


def body_of(docx: Path):
    return etree.fromstring(zipfile.ZipFile(docx).read("word/document.xml")).find(f"{W}body")


def on(parent, name: str) -> list:
    """Elements of that name that are switched on."""
    return [el for el in parent.iter(f"{W}{name}") if el.get(f"{W}val", "1") not in ("0", "false")]


def test_converted_page_holds_the_artifacts_text(built: Path) -> None:
    done = run(SCRIPTS / "check_text.py", EXAMPLE / "sample-artifact.html", built / "converted.html", "--root", "div.page",
               "--skip", "button.print")
    assert done.returncode == 0, done.stdout
    assert "left out by --skip 'button.print': 1 elements, 5 characters (Print)" in done.stdout
    assert "TEXT: identical, same order" in done.stdout
    assert "links equal: True (20 in the artifact, 20 converted)" in done.stdout
    assert "links inside the page without a bookmark: none" in done.stdout


def test_check_text_fails_on_the_print_button_unless_it_is_named(built: Path) -> None:
    done = run(SCRIPTS / "check_text.py", EXAMPLE / "sample-artifact.html", built / "converted.html", "--root", "div.page")
    assert done.returncode == 1
    assert "delete: artifact 'Print'" in done.stdout


def test_check_text_fails_when_a_word_is_lost(built: Path, tmp_path: Path) -> None:
    page = (built / "converted.html").read_text(encoding="utf-8")
    assert page.count("Cold matters more") == 1
    (tmp_path / "short.html").write_text(page.replace("Cold matters more", "Cold matters"), encoding="utf-8")
    done = run(SCRIPTS / "check_text.py", EXAMPLE / "sample-artifact.html", tmp_path / "short.html", "--root", "div.page",
               "--skip", "button.print")
    assert done.returncode == 1
    assert "TEXT: DIFFERENT" in done.stdout and "'more'" in done.stdout


def test_check_text_fails_when_a_link_is_lost(built: Path, tmp_path: Path) -> None:
    page = (built / "converted.html").read_text(encoding="utf-8")
    old = '<a href="#method">Part 3</a>'
    assert page.count(old) == 1
    (tmp_path / "nolink.html").write_text(page.replace(old, "Part 3"), encoding="utf-8")
    done = run(SCRIPTS / "check_text.py", EXAMPLE / "sample-artifact.html", tmp_path / "nolink.html", "--root", "div.page",
               "--skip", "button.print")
    assert done.returncode == 1
    assert "links equal: False" in done.stdout


def test_converter_stops_on_an_unknown_element(tmp_path: Path) -> None:
    page = (EXAMPLE / "sample-artifact.html").read_text(encoding="utf-8")
    (tmp_path / "new.html").write_text(page.replace('<h3 id="by-counter">', '<aside class="tip">New</aside><h3 id="by-counter">'), encoding="utf-8")
    done = run(EXAMPLE / "convert_sample.py", tmp_path / "new.html", FIX / "measure.json", tmp_path / "out.html")
    assert done.returncode != 0
    assert "no rule for <aside" in done.stderr
    assert not (tmp_path / "out.html").exists()


def test_hints_plan_the_pages(built: Path) -> None:
    hints = json.loads((built / "hints.json").read_text(encoding="utf-8"))
    words = [hints["blocks"][i]["words"] for i in hints["breaks"]]
    assert words == ["Part 1", "Part 2", "Part 3", "Appendix: the figures behind the report", "Sources"]
    kinds = {b["kind"] for b in hints["blocks"]}
    assert {"table", "pic", "lead", "legend", "note", "gap", "list", "text"} <= kinds
    assert len(hints["headers"]) == 3
    assert len(hints["bookmarks"]) == 13 and len(hints["links"]) == 16
    assert [b["imgs"][0][0] for b in hints["blocks"] if b["kind"] == "pic"] == [464.0, 388.3]  # widths in pt
    runs = [[hints["blocks"][a]["words"][:16], hints["blocks"][b]["kind"]] for a, b in hints["groups"]]
    assert ["When people ride", "note"] in runs  # heading + stacked bar + legend + note travel together
    assert ["From a passing b", "pic"] in runs


def test_hints_refuse_a_link_without_its_bookmark(built: Path, tmp_path: Path) -> None:
    page = (built / "converted.html").read_text(encoding="utf-8").replace('<a id="method"></a>', "")
    (tmp_path / "page.html").write_text(page, encoding="utf-8")
    done = run(SCRIPTS / "hints.py", tmp_path / "page.html", tmp_path / "hints.json")
    assert done.returncode != 0
    assert "method" in done.stderr


def test_word_file_gets_pages_rows_headers_and_bookmarks(built: Path, tmp_path: Path) -> None:
    done = run(SCRIPTS / "docx_patch.py", FIX / "sample-export.docx", built / "hints.json", tmp_path / "out.docx")
    assert done.returncode == 0, done.stderr
    assert "bookmarks: 13 (4 inside a paragraph, placed at its start)" in done.stdout  # the footnote numbers in the text
    body = body_of(tmp_path / "out.docx")
    size = body.find(f"{W}sectPr").find(f"{W}pgSz")
    assert (size.get(f"{W}w"), size.get(f"{W}h")) == ("11906", "16838")
    margins = body.find(f"{W}sectPr").find(f"{W}pgMar")
    assert {margins.get(f"{W}{edge}") for edge in ("left", "right", "top", "bottom")} == {"1273"}
    assert len(on(body, "pageBreakBefore")) == 5
    rows = list(body.iter(f"{W}tr"))
    assert len(on(body, "cantSplit")) == len(rows) == 53
    assert len(on(body, "tblHeader")) == 3
    names = [b.get(f"{W}name") for b in body.iter(f"{W}bookmarkStart") if b.get(f"{W}name", "").startswith("bm_")]
    assert len(names) == len(set(names)) == 13
    assert all(len(name) <= 40 for name in names)
    anchors = [h.get(f"{W}anchor") for h in body.iter(f"{W}hyperlink") if h.get(f"{W}anchor")]
    assert len(anchors) == 16 and set(anchors) == set(names)
    listed = [p for p in body.iter(f"{W}p") if p.find(f"{W}pPr") is not None and p.find(f"{W}pPr").find(f"{W}numPr") is not None]
    assert len(listed) == 9 and all(on(p, "widowControl") for p in listed)  # 3 + 2 nested + 4 sources


def test_word_file_takes_more_breaks_and_letter(built: Path, tmp_path: Path) -> None:
    done = run(SCRIPTS / "docx_patch.py", FIX / "sample-export.docx", built / "hints.json", tmp_path / "out.docx",
               "--breaks", "41", "--page", "letter")
    assert done.returncode == 0, done.stderr
    body = body_of(tmp_path / "out.docx")
    assert len(on(body, "pageBreakBefore")) == 6
    size = body.find(f"{W}sectPr").find(f"{W}pgSz")
    assert (size.get(f"{W}w"), size.get(f"{W}h")) == ("12240", "15840")


def test_word_file_of_another_page_is_refused(built: Path, tmp_path: Path) -> None:
    hints = json.loads((built / "hints.json").read_text(encoding="utf-8"))
    hints["text"] = hints["text"].replace("Riverbend", "Riverbank", 1)
    hints["sha256"] = "0" * 64
    (tmp_path / "hints.json").write_text(json.dumps(hints), encoding="utf-8")
    done = run(SCRIPTS / "docx_patch.py", FIX / "sample-export.docx", tmp_path / "hints.json", tmp_path / "out.docx")
    assert done.returncode != 0
    assert "they part at character 6, after 'Riverb'" in done.stderr
    assert not (tmp_path / "out.docx").exists()


def test_pages_finds_the_split_table_and_names_the_break(built: Path) -> None:
    done = run(SCRIPTS / "pages.py", FIX / "sample-round1.pdf", built / "hints.json")
    assert done.returncode == 1
    assert "page starts: 5 of 5 are first on their page" in done.stdout
    assert "kept on one page: 7 of 8 runs" in done.stdout
    assert "SPLIT pages 5-6" in done.stdout and "'The counters'" in done.stdout
    assert "next round: --breaks 41" in done.stdout
    assert "16 land on their bookmark's page, 0 on another page, 0 have no target" in done.stdout
    assert "pictures not found" not in done.stdout  # both pictures were placed by their size


def test_pages_passes_the_final_doc(built: Path) -> None:
    done = run(SCRIPTS / "pages.py", FIX / "sample-final.pdf", built / "hints.json", "--breaks", "41")
    assert done.returncode == 0, done.stdout
    assert "7 pages, 596 x 842 pt" in done.stdout
    assert "kept on one page: 8 of 8 runs" in done.stdout
    assert "RESULT: pages are in order" in done.stdout


def test_pages_refuses_the_pdf_of_another_text(built: Path, tmp_path: Path) -> None:
    hints = json.loads((built / "hints.json").read_text(encoding="utf-8"))
    hints["text"] = hints["text"].replace("Riverbend", "Riverbank", 1)
    (tmp_path / "hints.json").write_text(json.dumps(hints), encoding="utf-8")
    done = run(SCRIPTS / "pages.py", FIX / "sample-final.pdf", tmp_path / "hints.json")
    assert done.returncode != 0
    assert "text and PDF part at character" in done.stderr


def test_final_doc_matches_the_page(built: Path) -> None:
    done = run(SCRIPTS / "check_doc.py", built / "converted.html", FIX / "sample-final-export.html")
    assert done.returncode == 0, done.stdout
    assert "TEXT: identical, same order" in done.stdout
    assert "links inside the document: 16 uploaded, 16 in the Doc; without a target: none" in done.stdout
    assert "list entries: 9 uploaded, 9 in the Doc" in done.stdout


def test_check_doc_fails_on_a_doc_with_other_text(built: Path, tmp_path: Path) -> None:
    export = (FIX / "sample-final-export.html").read_text(encoding="utf-8")
    assert "Riverbend" in export
    (tmp_path / "export.html").write_text(export.replace("Riverbend", "Riverbank", 1), encoding="utf-8")
    done = run(SCRIPTS / "check_doc.py", built / "converted.html", tmp_path / "export.html")
    assert done.returncode == 1
    assert "TEXT: DIFFERENT" in done.stdout


def test_converter_stops_on_an_element_without_a_rule_at_any_depth(tmp_path: Path) -> None:
    page = (EXAMPLE / "sample-artifact.html").read_text(encoding="utf-8")
    for name, old, new in (("top", '<section id="counts">', '<aside>A loose line under the root.</aside><section id="counts">'),
                           ("deep", '<section id="counts">', '<section id="counts"><aside>A loose line in a section.</aside>')):
        assert page.count(old) == 1
        (tmp_path / f"{name}.html").write_text(page.replace(old, new), encoding="utf-8")
        done = run(EXAMPLE / "convert_sample.py", tmp_path / f"{name}.html", FIX / "measure.json", tmp_path / f"{name}-out.html")
        assert done.returncode != 0 and "no rule for <aside" in done.stderr, name
        assert not (tmp_path / f"{name}-out.html").exists()
