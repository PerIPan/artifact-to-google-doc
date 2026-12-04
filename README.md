# Artifact → Google Doc

A Claude Code skill. A Claude artifact (or any self-contained HTML page) becomes a Google Doc, a Word file and a PDF:
the same text, charts as pictures, working links inside the document, pages that break where a reader expects.

Google Docs has no faithful HTML import. Uploaded as it is, a designed page loses its grids, charts, SVG drawings,
page breaks and the targets of its in-document links, with no warning. This skill rebuilds the page from the elements
Google keeps and checks the result against Google's own exports.

## What comes out

- **The artifact's text: every character except spaces, in the same order.** The skill uploads only after its
  text check passes. Words inside a drawing stay in its picture. Text for screen readers only and buttons are left
  out, and named in the report.
- **Charts as pictures, tables as tables.** CSS bars and stacked bars are drawn as PNG; SVG and canvas drawings are
  screenshots with their description as alt text.
- **Links inside the document that work**, in Google Docs and in its PDF. Each one is checked to land on the page of
  its target.
- **Each top-level section on a new page. Tables and charts whole wherever they fit on a page.** A section under
  300 characters shares its page with the next. A table longer than a page continues at a row boundary, with its
  header row repeated.
- **A4 or US Letter.**
- **Three files of the same document:** the Google Doc, the Word file it was made from, Google's PDF export.

## What does not

- Fonts: Arial, and Courier New for code. Web fonts do not arrive in Google Docs.
- Panels side by side are stacked. Rounded corners, shadows and letter-spacing are left out.
- Interactive parts (tab strips, buttons, theme switches) are left out; tab panels are written one after the other.
- Some pages end early: the price of whole tables.
- Page breaks are manual. After the text is edited in Google Docs, some need moving by hand.
- A change to the artifact means a new Doc with a new link: the Google Drive connector creates files, it never edits
  them.
- Not a one-click converter. Claude writes a small converter for each artifact, with the library in `scripts/`.

## How it works

```
artifact.html ─ convert.py ─▶ converted.html ─ check_text ─▶ upload as HTML ─▶ Doc 1 ─ export ─▶ base.docx
base.docx ─ docx_patch (hints, --breaks) ─▶ roundN.docx ─ upload ─▶ Doc N ─ export PDF ─ pages.py ─┐
        ▲──────────────────────── more --breaks ◀──────────────────────────────────────────────────┘
last Doc ─ export HTML ─ check_doc ─▶ report
```

1. The artifact is rebuilt as plain headings, paragraphs, lists, tables with inline cell styles and PNG pictures.
2. A script compares the text of both pages, character by character.
3. Google Drive converts that page into a Doc. Its Word export gets page size, page breaks, whole rows, repeated
   header rows and real bookmarks, and goes back to Google Drive.
4. Google's PDF of the new Doc is read: where a table or chart that fits on one page still crosses a page end, a
   page break goes before it, and the round repeats.
5. The final Doc's HTML export is compared with the converted page: text, links, bookmarks, pictures, tables.

Details: [SKILL.md](artifact-to-google-doc/SKILL.md) and its `references/`.

## Needs

- Claude Code with the Google Drive connector (create, download, trash). No Google API key, no service account.
- [uv](https://docs.astral.sh/uv/). Each script names its own Python packages; no Python package is installed by
  hand.
- Chromium for Playwright, only for artifacts with drawings or tables to measure, or built by their own scripts:
  `uv run --with playwright playwright install chromium`.

## Install

```bash
git clone https://github.com/PerIPan/artifact-to-google-doc.git
ln -s "$PWD/artifact-to-google-doc/artifact-to-google-doc" ~/.claude/skills/artifact-to-google-doc
```

Then, in Claude Code: "Export this artifact to a Google Doc: <link or file>".

## Example and tests

`artifact-to-google-doc/example/` holds a made-up report (bike counters of a made-up city) and its converter.
`artifact-to-google-doc/tests/fixtures/` holds the browser's measures and Google's own exports of that sample, so
the route is replayed offline, from the converter to the Doc check:

```bash
uv run --with pytest --with beautifulsoup4 --with lxml --with pymupdf pytest -q artifact-to-google-doc/tests
```

The fixtures belong to the sample's text. After a change to the sample or its converter, run the route once through
Google Drive and replace them (`measure.json` and `shots/`: from `render.py`; `sample-export.docx`: Word export of
the Doc made from the HTML; `sample-round1.pdf`: PDF after the first patch; `sample-final.pdf` and
`sample-final-export.html`: the Doc after `--breaks 41`).

## Tested

4 December 2026, Google Drive connector in Claude Code, macOS:

- the sample: 7 pages, 2 rounds, every check passing (its exports are the test fixtures);
- a second made-up report, converted by a fresh Claude session with only SKILL.md to go on: every check passing.
  That run is not kept in this repo.

What Google's import kept and dropped on that day:
[references/google-import.md](artifact-to-google-doc/references/google-import.md). Google can change its import
without notice. A change that touches text, links or page breaks fails the checks; a change in looks is seen only
on the page pictures the skill makes at the end.

## Other tools

None found that replaces this route: [docs/COMPARISON.md](docs/COMPARISON.md).

## Licence

MIT
