# Other ways from HTML to a Google Doc

Looked at on 4 December 2026. "Unverified" means read about, not run.

## The need

A designed HTML page (CSS grid, CSS and SVG charts, footnote links) as an editable Google Doc with sensible pages,
from a headless machine, through the Google Drive connector of Claude Code: no signed-in browser, no Google API
key (headless Chromium only to photograph drawings and measure tables).

## What exists

| Tool | Route | Why it does not replace this skill |
|---|---|---|
| Google Drive's own HTML conversion | Upload HTML, get a Doc | Drops grids, SVG, every page break and the targets of in-document links. It is the first step of this skill, not the whole of it. |
| Browser extensions ("Claude to PDF, Word and Google Docs" and similar) | Run in Chrome on the open chat | Need a browser with a signed-in user. Unverified. |
| Markdown-to-Docs tools (gravitas-md2gdocs, markgdoc, a-bonus/google-docs-mcp) | Markdown through the Google Docs API | Need a Google API login. Markdown holds no layout, charts or page breaks. Unverified. |
| `mcp-gdocs` (PyPI 0.1.0, April 2026) | Markdown to a Word file to Drive | No pictures, no page breaks. Unverified. |
| Anthropic's `docx` skill | Builds Word files with docx-js | No HTML input and no Google Docs route. Its notes agree on two points used here: widths in absolute units, and page breaks set on paragraphs. |
| pandoc | HTML to a Word file | The HTML reader ignores CSS: no cell borders, colours, widths or pictures drawn by CSS. |
| LibreOffice headless | HTML to a Word file | Heavy to install; its own page breaks do not match Google's. |
| `html-docx-js` | Embeds HTML in a Word file (altChunk) | Google Docs does not read altChunk. |
| `pdf2docx`, PDF import | PDF to an editable file | Text boxes, not paragraphs and tables: not editable in any useful way. |

## Worth a trial later

Two libraries write a Word file straight from HTML and could replace the first upload and export (steps 7 and the
`base.docx` of this skill), which would save one Google round:

- `docx` (dolanmiu, MIT) with its HTML module. How much CSS it keeps: unverified.
- `@turbodocx/html-to-docx` (MIT): page breaks, page size, repeated table header, data-URI pictures are documented.
  Keep-with-next only for headings, table borders set for the whole table, no documented cell backgrounds or
  in-document links. Unverified.

Neither removes the need for the rounds: only Google's PDF shows where Google breaks a page.

## What this skill adds

- A text check that gates the upload, and a Doc check after it.
- Pictures for CSS charts without a browser (PNG written by the library).
- Pagination planned from the page's structure and corrected against Google's own PDF.
- Real bookmarks for in-document links, each one verified in the PDF.
