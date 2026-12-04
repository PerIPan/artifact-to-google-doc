# Pages: the Word-file rounds

Google decides where a page ends, and it keeps no table together. The only reliable tool is a page break before a
block, and the only reliable judge is Google's own PDF. So: patch, upload, export the PDF, check, repeat.

## What is planned (hints.py)

- Page starts: every block marked `data-sec="1"`, except after a short opener.
- Runs kept on one page: a table or picture, with the headings and labels directly before it and the legend, short
  note and further tables or pictures directly after it.
- Tables with a header row (every cell of the first row is a `th`): the row is printed again on each following page.
- Bookmarks and the links to them.
- The sizes of the pictures in blocks without text: `pages.py` finds those blocks in the PDF by them.

Blocks are numbered in page order; `hints.json` lists them (`i`, `kind`, `words`). `--breaks` takes those numbers.

## A round

```bash
uv run $S/docx_patch.py dl/base.docx build/hints.json build/roundN.docx --breaks <list>   # first round: no --breaks
# upload build/roundN.docx as a Word file (converted to a Doc); trash the Doc of the round before
# export the new Doc as PDF -> dl/roundN.pdf
uv run $S/pages.py dl/roundN.pdf build/hints.json --breaks <the same list>
```

`base.docx` is always the Word export of the Doc made from the HTML upload. Every round patches that same file;
never patch a patched file.

## Reading pages.py

| Line | Meaning | Do |
|---|---|---|
| `text and PDF part at character N` | The PDF is not this page's Doc, or Google changed a character | Check which file was exported. A real difference: fix the converter, start again from the HTML upload. |
| `page starts: 9 of 10 are first on their page; NOT: […]` | A page break did not take | Look at that page; the block is probably a table (the break sits on an empty line before it). |
| `SPLIT pages 5-6 … blocks 41-44` | A run crosses a page end, and fits on one page | Next round with the printed `--breaks` list. |
| `longer than a page (pages 4-5, about 1241 pt of 714)` | The run cannot fit on one page. It is left where it starts: a break before it would only leave a near-empty page | Accept: it continues at a row boundary, header row repeated. Name it in the report. (When less than a quarter of a page was left where it starts, it is listed as SPLIT and gets a break.) |
| `next round: --breaks 13,22,50   (by estimate: [50])   (for headings: [22])` | 13 is certain; 50 was predicted from the shift; 22 brings a stranded heading to its text | Use the whole list. An estimate that proves wrong is reported as "not needed" next round. |
| `page break before block N was not needed` | The run would have fitted on the page before | The printed list already leaves it out. |
| `headings left as the last text on a page: 1 [(22, 3, 'Method')]` | A heading parted from what follows it | Its break is in the printed list. "what follows does not fit under it": nothing to do. |
| `pictures not found in the PDF by their size: blocks […]` | A picture could not be told apart; its page is taken from the text around it | Look at that picture's page on the contact sheets. |
| `links inside the document: … 0 on another page, 0 have no target` | Every link lands on its bookmark's page | Anything else: the bookmark step failed; read docx_patch.py's report. |
| `pages less than a quarter full (look at them): page 6 (14%)` | Not a failure: the price of a whole table on the next page. The last page is not counted | Look at the page; name it in the report. |
| `RESULT: pages are in order`, exit 0 | Done | Go to the final checks. |

Expect 2 to 4 rounds. More than 8: stop, look at the contact sheets, and report what is left instead of chasing it.

## Look at the pages

Numbers do not see everything. After the last round (`dl/final.pdf` is a copy of the last round's PDF):

```bash
cp dl/roundN.pdf dl/final.pdf
uv run $S/pdf_pages.py dl/final.pdf build/pages
```

Read every `sheet-N.png` (12 pages each), then single pages where something looks off. Look for: a picture or table
past the right edge, a column squeezed into one word per line, a legend wrapping badly, a page with only a line or
two, text that should be a heading and is not, colours that did not arrive.

Fixes in the converter (widths, sizes, order) mean a new HTML upload and a new `base.docx`: the rounds start again,
and the old `--breaks` list no longer applies (block numbers may have moved).

## What stays imperfect, and is said in the report

- Pages that end early: the price of whole tables.
- A run longer than a page starts where the text before it ends and continues on the next page, at a row boundary.
- Manual page breaks: after someone edits the text or changes the page size in Docs, some will sit in the wrong
  place and need moving by hand.
- A4 by default; `--page letter` for US Letter. Both keep the 468 pt text width, so nothing reflows between them
  except the page length.
