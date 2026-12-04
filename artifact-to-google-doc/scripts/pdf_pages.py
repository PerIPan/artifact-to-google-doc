# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf"]
# ///
"""Turn a PDF export into pictures to look at: one PNG per page, and contact sheets of twelve pages each.

Look at the contact sheets first (page breaks, white space, a table running over); open single pages for detail.
Usage: uv run pdf_pages.py <export.pdf> <outdir> [--dpi 90] [--per-sheet 12]
"""
import argparse
from pathlib import Path

import pymupdf


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("outdir", type=Path)
    ap.add_argument("--dpi", type=int, default=90)
    ap.add_argument("--per-sheet", type=int, default=12)
    args = ap.parse_args()
    src = pymupdf.open(args.pdf)
    args.outdir.mkdir(parents=True, exist_ok=True)
    for number, page in enumerate(src, 1):
        page.get_pixmap(dpi=args.dpi).save(args.outdir / f"page-{number:02d}.png")
    cols, scale, gap = 4, 0.42, 14
    w, h = src[0].rect.width, src[0].rect.height
    for first in range(0, src.page_count, args.per_sheet):
        pages = range(first, min(first + args.per_sheet, src.page_count))
        rows = (len(pages) + cols - 1) // cols
        sheet = pymupdf.open()
        page = sheet.new_page(width=cols * (w * scale + gap) + gap, height=rows * (h * scale + gap + 12) + gap)
        for n, pno in enumerate(pages):
            x = gap + (n % cols) * (w * scale + gap)
            y = gap + 12 + (n // cols) * (h * scale + gap + 12)
            rect = pymupdf.Rect(x, y, x + w * scale, y + h * scale)
            page.show_pdf_page(rect, src, pno)
            page.draw_rect(rect, color=(0.6, 0.6, 0.6), width=0.5)
            page.insert_text((x, y - 3), f"page {pno + 1}", fontsize=9)
        target = args.outdir / f"sheet-{first // args.per_sheet + 1}.png"
        page.get_pixmap(dpi=150).save(target)
        print(target)
    print(f"{src.page_count} pages, {w:.0f} x {h:.0f} pt, in {args.outdir}")


main()
