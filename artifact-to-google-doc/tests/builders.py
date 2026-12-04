"""Small hand-made inputs for the tests: converted pages, PDFs laid out as Google prints them, minimal Word files."""
import subprocess
import sys
import zipfile
from pathlib import Path

import pymupdf

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
from gdoc_html import Doc, base_css, img, png  # noqa: E402

PAGE_W, PAGE_H = 595.28, 841.89  # A4
M = (PAGE_W - 468) / 2  # margin
PNG = png(40, 30, [(40, (30, 90, 200))])
PICTURE = img(PNG, 400)  # 400 x 300 pt in the page

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"')


def run(script: str, *args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True, check=False)


def page_and_hints(folder: Path, name: str, build) -> Path:
    """Write a converted page with the library (build(doc) emits the blocks) and its hints. Returns the hints path."""
    doc = Doc()
    build(doc)
    (folder / f"{name}.html").write_text(doc.page("t", base_css()), encoding="utf-8")
    done = run("hints.py", folder / f"{name}.html", folder / f"{name}.json")
    assert done.returncode == 0, done.stderr
    return folder / f"{name}.json"


def pdf(path: Path, pages: list[list[tuple]], links: tuple = ()) -> Path:
    """pages: per page a list of ("text", y, words) and ("img", y0, y1), top to bottom. Pictures are 400 pt wide.
    links: (page, (x0, y0, x1, y1), target page)."""
    out = pymupdf.open()
    for items in pages:
        page = out.new_page(width=PAGE_W, height=PAGE_H)
        for item in items:
            if item[0] == "text":
                page.insert_text((M, item[1]), item[2], fontsize=11, fontname="helv")
            else:
                page.insert_image(pymupdf.Rect(M, item[1], M + 400, item[2]), stream=PNG, keep_proportion=False)
    for pno, rect, dest in links:
        out[pno].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(*rect), "page": dest, "to": pymupdf.Point(M, 100)})
    out.save(path)
    return path


def para(text: str = "", pic: bool = False, link: str | None = None) -> str:
    run_ = f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>' if text else ""
    if link:
        run_ = f'<w:hyperlink w:anchor="{link}">{run_}</w:hyperlink>'
    drawing = "<w:r><w:drawing><wp:inline/></w:drawing></w:r>" if pic else ""
    return f"<w:p>{drawing}{run_}</w:p>"


def table(*cells: str) -> str:
    return "<w:tbl><w:tr>" + "".join(f"<w:tc>{c}</w:tc>" for c in cells) + "</w:tr></w:tbl>"


def docx(path: Path, body: str) -> Path:
    """A Word file with only what docx_patch.py reads: the body and the page settings."""
    xml = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>{body}'
           '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" w:bottom="1440" w:left="1440" w:right="1440"/>'
           "</w:sectPr></w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    return path
