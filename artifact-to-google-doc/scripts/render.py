# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright"]
# ///
"""Open the artifact once in headless Chromium: screenshot what a Doc cannot draw, measure the tables.

Usage: uv run render.py <artifact.html> <outdir> [--shot "svg.chart"] [--shot canvas] [--tables "table"]
                                             [--root "main"] [--css "<rules>"] [--width 1000] [--dump]
       --shot: selector of the elements the converter turns into pictures, and only those: an icon that also
               matches gets a number too and shifts every picture after it. Repeat the option per kind.
       --root: the content element; its width is recorded, to size a picture by its share of the page
       --css:  rules added before anything is measured, e.g. to show the panels of all tabs:
               --css ".tab-panel { display: block !important }". Every <details> is opened by default.
Writes  <outdir>/shots/<n>.png   one picture per element matched by --shot, in page order, on white, 3x
        <outdir>/measure.json    content_width, the pictures' sizes and each table's column widths (px), in page order.
                                 An element with no size (hidden) keeps its number, with "file": null.
        <outdir>/rendered.html   with --dump: the page as the browser built it (for artifacts made by scripts)
Chromium: `uv run --with playwright playwright install chromium` once, or an already cached headless shell.
"""
import argparse
import glob
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("artifact", type=Path)
    ap.add_argument("outdir", type=Path)
    ap.add_argument("--shot", action="append", default=[], help="CSS selector of elements to turn into pictures")
    ap.add_argument("--tables", default="table", help="CSS selector of the tables to measure")
    ap.add_argument("--root", default="body", help="CSS selector of the content element")
    ap.add_argument("--css", default="", help="CSS rules added to the page before measuring")
    ap.add_argument("--width", type=int, default=1000, help="viewport width in px (the desktop layout)")
    ap.add_argument("--dump", action="store_true")
    args = ap.parse_args()
    out = args.outdir
    (out / "shots").mkdir(parents=True, exist_ok=True)
    text = args.artifact.read_text(encoding="utf-8")
    page_file = args.artifact
    if "<html" not in text[:2000].lower():  # an artifact stored as a bare body: wrap it as a page
        page_file = out / "page.html"
        page_file.write_text('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" '
                             'content="width=device-width,initial-scale=1"></head><body>' + text + "</body></html>",
                             encoding="utf-8")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception:  # noqa: BLE001  no browser installed for this Playwright: use a cached headless shell
            cached = sorted(glob.glob(str(Path.home() / "Library/Caches/ms-playwright/chromium_headless_shell-*/*/*headless*shell*"))
                            + glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-*/*/*headless*shell*")))
            if not cached:
                raise SystemExit("no Chromium: run `uv run --with playwright playwright install chromium` once")
            browser = p.chromium.launch(executable_path=cached[-1])
        page = browser.new_page(viewport={"width": args.width, "height": 900}, device_scale_factor=3, color_scheme="light")
        try:
            page.goto(page_file.resolve().as_uri(), wait_until="networkidle", timeout=20000)
        except Exception:  # noqa: BLE001  a script that keeps the network busy: the loaded page is enough
            page.goto(page_file.resolve().as_uri(), wait_until="load")
        page.evaluate("document.fonts.ready")
        page.add_style_tag(content="html, body { background: #fff !important; } " + args.css)  # white, as on paper
        page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
        root = page.query_selector(args.root)
        content_width = root.bounding_box()["width"] if root and root.bounding_box() else None
        if content_width is None:
            print(f"warning: --root {args.root!r} matches nothing visible; content_width is not recorded")
        shots = []
        for selector in args.shot:
            matched = page.query_selector_all(selector)
            if not matched:
                print(f"warning: --shot {selector!r} matches nothing")
            for el in matched:
                box = el.bounding_box()
                entry = {"n": len(shots), "selector": selector, "file": None, "width": 0, "height": 0,
                         "label": el.get_attribute("aria-label") or ""}
                if not box or box["width"] < 1 or box["height"] < 1:
                    entry["skipped"] = "no size: hidden? show it with --css"
                else:
                    entry.update(file=f"shots/{len(shots)}.png", width=box["width"], height=box["height"])
                    el.screenshot(path=str(out / entry["file"]))
                shots.append(entry)
        tables = page.evaluate(
            """sel => [...document.querySelectorAll(sel)].map((t, n) => {
                const first = t.querySelector('tr');
                return {n, cls: t.className, width: t.getBoundingClientRect().width,
                        cols: first ? [...first.children].map(c => c.getBoundingClientRect().width) : [],
                        head: first ? [...first.children].map(c => c.textContent.trim().slice(0, 30)) : []};
            })""", args.tables)
        if args.dump:
            (out / "rendered.html").write_text(page.content(), encoding="utf-8")
        browser.close()
    (out / "measure.json").write_text(json.dumps({"viewport": args.width, "content_width": content_width, "shots": shots,
                                                  "tables": tables}, indent=1), encoding="utf-8")
    print(f"content width: {content_width} px")
    for s in shots:
        if s["file"] is None:
            print(f"picture {s['n']}: {s['selector']} NOT TAKEN ({s['skipped']})")
        else:
            print(f"picture {s['n']}: {s['selector']} {s['width']:.0f} x {s['height']:.0f} px -> {s['file']}")
    for t in tables:
        print(f"table {t['n']}: {[round(c) for c in t['cols']]} {t['head'][:1]}")


main()
