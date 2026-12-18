# Office census: what would a text extract miss?

This script lists what a plain text extract of a `.docx` or `.pptx` would leave
out. It also reads the values behind native PowerPoint charts. It opens the
file as a ZIP container, so it needs no Office library and no vision model.

```bash
uv run office_census.py report.docx   # prints JSON
uv run office_census.py deck.pptx
uv run office_census.py --check       # self-test on two synthetic files (CI)
```

| File | Reported |
|---|---|
| `.docx` | Tracked insertions and deletions, comments, field codes, content controls, numbered paragraphs, embedded files, and the character count with and without nested text |
| `.pptx` | Per slide: text length, pictures, groups, native tables, SmartArt, alternate content, hidden flag. Per deck: speaker notes, SmartArt text, chart values and whether each chart's workbook is embedded or linked |

Limits:

- It reads the main Word document and the standard chart type. It does not read
  headers, footers, footnotes or the newer `chartEx` charts (waterfall, funnel).
- `numbered_paragraphs_direct` counts numbering set on the paragraph itself.
  Numbering that comes from a style is not counted.
- The JSON contains author names and document text. Treat it as private.

Background: [doc 09](../../docs/09-office-formats.md) and GP-48 in
[doc 05](../../docs/05-good-practices.md).
