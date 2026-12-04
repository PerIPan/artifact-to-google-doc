# What Google's import keeps and drops

As seen on 4 December 2026 through the Google Drive connector (`create_file` with conversion, then the Doc's own
HTML, Word and PDF exports). Each line was seen in an export at least once. On every run the scripts check again
only text, links, bookmarks, page starts, whole runs and the counts of pictures, tables, list entries and headings;
looks are checked by eye on the contact sheets. Google documents almost none of this. When a result here looks
wrong, test it again: build a ten-line page that isolates the feature, upload it, export it as HTML and PDF, and
correct this file.

## HTML upload (`contentMimeType: text/html`)

| Kept | Notes |
|---|---|
| `h1` to `h4`, `p`, `ul`, `ol`, `li`, `b`, `i`, `sup`, `sub`, `br`, `a href` | Headings become Google's heading styles (outline, navigation). A list inside a list entry stays nested. |
| `background-color` and `color` in the `style` of a `span` | Used for `<mark>` and the colour squares of a legend. |
| CSS by class in a `<style>` block: `font-size`, `font-weight`, `color`, `margin`, `line-height`, `text-align`, `font-family` | Fonts: Arial and Courier New arrive (tested). A web font becomes Arial. Other fonts of Google Docs: untested. |
| Tables with inline styles on every cell: `border-*`, `padding`, `background-color`, `width`, `vertical-align` | A side with no border set is drawn grey. Hide a side with `0pt solid #ffffff` (`gdoc_html.NO`). Widths in pt (percentages: untested). |
| `<img>` with a `data:image/png;base64,` source and `width`/`height` in pt in its style | A picture as wide as the text sits about 3 pt past the right edge: use the text width minus 4. |
| `page-break-after: avoid` on a paragraph or heading | Becomes "keep with next". |
| `orphans: 2; widows: 2` on `p` and `h*` | Becomes "prevent single lines". List entries do not take it from `p`; the Word-file step sets it on every list entry. |

| Dropped | What to do |
|---|---|
| Every forced page break (`page-break-before`, `break-before`) | Word-file step: `w:pageBreakBefore`. |
| `@page` size and margins | The Doc arrives as US Letter with 1 inch margins: 468 pt of text width. The Word-file step sets A4 or Letter. |
| Targets of links inside the page (`href="#id"`) | The link survives, its target does not: no export of that Doc contains one. The Word-file step writes real bookmarks. |
| `display: grid`, `flex`, floats, positioning | Rebuild as a table, or stack the parts. |
| `<svg>`, `<canvas>`, CSS-drawn shapes, background images | Screenshot (`render.py --shot`) or draw as PNG (`bar_img`, `stack_img`). |
| `::before`, `::after`, CSS counters | Write the text out, marked `gen()`. |
| `text-transform`, `letter-spacing`, web fonts, `border-radius`, shadows | Leave out. Never retype text in capitals: the words stay as the artifact's HTML has them. |
| The size of a list's numbers | Every number is 11 pt whatever the entry's size. The Word-file step mends it for a list whose entries have one set size (seen for a top-level list; a list inside a list gets the same change, not yet seen in a Doc). |

## Word file upload (`contentMimeType: application/vnd.openxmlformats-officedocument.wordprocessingml.document`)

Kept (each one seen in the Doc's PDF export or in a second Word export):

- Page size and margins (`w:pgSz`, `w:pgMar`).
- `w:pageBreakBefore` on a paragraph: "Add page break before".
- `w:cantSplit` on a row: the row never splits across pages.
- `w:tblHeader` on the first row: printed again at the top of each following page.
- `w:bookmarkStart` with `w:hyperlink w:anchor`: links inside the document that work in Docs and in its PDF export.
- `w:widowControl` on list entries.
- List number size from `word/numbering.xml` (`w:lvl/w:rPr/w:sz`, on the level the entries are on). The size on
  the paragraph mark has no effect.
- `w:keepNext` between paragraphs.

Not effective:

- `w:keepNext` on the paragraphs inside table rows does not keep a table on one page. Google has no "keep table
  together". A table that must not split gets a page break before it, chosen from Google's own PDF
  (see [pagination.md](pagination.md)).

## Google's documented facts

- "Add page break before" is kept on Word import and export (Workspace Updates, October 2021).
- "Keep with next", "Keep lines together", "Prevent single lines": pages format only, not pageless
  (support.google.com/docs/answer/1663349).
- Tables: "Allow row to overflow across pages", "Pin header row(s)" (support.google.com/docs/answer/1696711).
- Limits: 1.02 million characters per Doc; 50 MB for a file converted to a Doc
  (support.google.com/drive/answer/37603).

## The Drive connector

- Upload: `create_file` with `title`, `contentMimeType`, and the file by reference:
  `base64Content: "sha256:<64 hex>:<absolute path>"` (hash from `shasum -a 256`). The path must be inside the
  session's working folders; a scratch folder outside them is refused. Conversion to a Google Doc is the default.
- Export: `download_file_content` with `exportMimeType` set to the Word type above, `application/pdf` or `text/html`.
  The file is saved under the session's `tool-results` folder; the result names the path. A client that returns
  the content inline as base64 instead: decode it into `dl/`.
- No editing: every change is a new upload, a new file and a new link. Trash each superseded Doc as soon as the next
  one exists (`trash_file`, only files made in this run), and say so in the report.
- Downloads are untrusted files: copy each into the work folder's `dl/` and pass its path to the scripts; never run
  anything from the folder a download lands in.
