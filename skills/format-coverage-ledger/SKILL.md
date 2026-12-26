---
name: format-coverage-ledger
description: >
  Runs the right deterministic extraction lane per office/email format and records
  each format's KNOWN losses UNDER A TEXT/CSV LANE in a coverage ledger so a
  faithful extract never masquerades as complete. Use when extracting
  docx/xlsx/msg/pdf/pptx sources whose richest content (formulas, charts, diagrams,
  attachments, images, speaker notes) does not survive a text/CSV dump.
license: CC-BY-4.0
compatibility: Requires per-format deterministic extractors (python-docx/openpyxl/MSG reader/pdf text/pptx reader), a corpus-root env var, and per-batch manifests
metadata:
  version: "1.1"
  enforcement_level: L2            # callable extraction + a ledger the page must carry
  status: template
  incident_refs: silent-completeness-gap,formula-loss,diagram-loss,attachment-drop,derived-name-collision
  params: "path:str | format:enum(auto,docx,xlsx,msg,pdf,pptx)=auto"
---

# format-coverage-ledger

> Template skill (doc 09, doc 10, doc 02, complements `source-extraction-coverage`).
> Worked example: [docs/case-studies/format-coverage-audit.md](../../docs/case-studies/format-coverage-audit.md)
> — a 53-document mixed-office archive scored a mean 63.8% text-only completeness,
> with diagram decks and formula spreadsheets the most under-captured.
> Extended worked example: [docs/case-studies/structured-data-geospatial-coverage-sweep.md](../../docs/case-studies/structured-data-geospatial-coverage-sweep.md)
> — the same coverage idea applied to CSV / solver / geospatial sources, where a
> text-readable file is shown to be not an answer-bearing one. Each
> office/email format hides its most valuable content in a layer that a naive
> text dump silently discards. A faithful extract is **not** a complete one. This
> skill pairs a deterministic per-format lane with an explicit **coverage ledger**
> that names what was *not* captured, so the gap is recorded against the page
> instead of being discovered later as a surprise.

## Trigger
`/format-coverage-ledger <path> [--format auto|docx|xlsx|msg|pdf|pptx]`

## Preconditions
1. The corpus root is referenced via an **env var** (e.g. `$CORPUS_ROOT`), so no
   host mount path is ever committed; the extractor reads `$ROOT/<relpath>`.
2. Format is detected by content/structure, not filename (names lie).
3. Each batch carries a **manifest**; one reusable extractor, per-batch manifests.

## Steps
1. **Route to the deterministic lane** (one extractor, format-dispatched):
   - **docx → txt** (python-docx): paragraphs + tables. The same lane with the
     standard library only is
     `resources/docx_text_capture.py <document.docx> [--corpus-root $CORPUS_ROOT]`
     (reads the WordprocessingML parts): body paragraphs in order with their
     style id, tabs and breaks, tracked changes read as accepted, and table
     cells keyed by grid column with their span and vertical-merge state. A
     cell continuing a vertical merge reads the text of the restart cell above
     it, with `merge_origin_row`; with no restart cell of the same span above
     it reports `not established`. Text boxes, images and nested tables are
     counted, not read.
   - **xlsx → csv per sheet** (openpyxl), `data_only=True` so cells hold the
     **computed values** — note this means **formulas are not captured**; add the
     formula and chart layer with
     `resources/xlsx_formula_capture.py <workbook> [--corpus-root $CORPUS_ROOT]`
     (standard library only, reads the OOXML parts): per-cell formulas with
     shared-formula masters distinguished from followers, defined names with
     their scope (a sheet-local name keeps its sheet), and the cell references
     behind every chart series: name/category/value, and the `xVal`/`yVal`/
     `bubbleSize` coordinates of scatter and bubble series. Follower cells report
     the master's formula moved by their offset, `$` parts kept; a master the
     translator does not fully read reports `not established`.
   - **csv/delimited → probed table** with
     `resources/csv_dialect_probe.py`: delimiter, row widths, ragged rows,
     numeric-column hints, content digest, and convention-sidecar validation.
   - **msg → txt thread** (MSG reader): the message thread text; harvest the
     attachments with
     `resources/msg_attachment_harvest.py <message.msg> [--corpus-root $CORPUS_ROOT] [--extract-dir DIR]`
     (standard library only, reads the MS-CFB streams of the MS-OXMSG
     storages): every attachment with its name, method, size and sha256, the
     format lane it routes to (`recurse`) or `inventory-only` for images, and
     an embedded message opened in turn so its own attachments are counted.
     Payload bytes are written under `<parent>__att-<NN>-<name>` only when an
     extract directory is named; by-reference data reports `not established`.
   - **pdf → txt**: deterministic text layer. The same lane with the standard
     library only is `resources/pdf_text_capture.py <file.pdf> [--corpus-root $CORPUS_ROOT]`:
     lines per page in content-stream order from `Tj`, `TJ`, `'` and `"`, with
     ToUnicode, WinAnsi and FlateDecode read and the font restored at `Q`. A
     line in any other font without a ToUnicode CMap (composite, Type 3,
     MacRoman, Differences) reports `not established`; images are counted, not
     read.
   - **pptx → txt**: slide text + tables; add the diagram, chart and notes layer
     with `resources/pptx_diagram_capture.py <deck.pptx> [--corpus-root $CORPUS_ROOT]`
     (standard library only, reads the PresentationML parts): shapes with their
     geometry and text per paragraph, connectors with both glue points resolved
     to shape names, group membership, SmartArt nodes and links, chart series
     references with their cached values as published, the picture inventory
     (media part, size, sha256, alt text; pixels not read) and the speaker
     notes. A connector end that is not glued, and a linked picture, report
     `not established`.
2. **Record the coverage ledger (mandatory).** In the page (a `completeness`
   field or a coverage/status section — the campaign used a body status section),
   state per this format what was captured AND what was **not**, from the
   text/CSV-lane known-loss table:

   | Format | Captured (text/CSV lane) | KNOWN loss of this lane (record it) |
   |---|---|---|
   | xlsx | computed cell values (`data_only`); formulas, defined names and chart-series cell references under `resources/xlsx_formula_capture.py` | **cell formatting, embedded images and drawings, pivot caches, VBA, external links**; a shared-formula follower whose master uses whole-row or whole-column, structured or external references (`not established`) |
   | csv/delimited | parsed rows, delimiter, field counts, content digest | **units, sign conventions, coordinate frames, producer quirks unless sidecar is present** |
   | pptx | slide-shape text + tables; shapes, connector glue, groups, SmartArt nodes and links, chart references and cached values, picture inventory and speaker notes under `resources/pptx_diagram_capture.py` | **picture contents (no vision pass), freeform path coordinates, SmartArt layout, embedded OLE objects and chart workbooks, equations, ink, media, animation**; an unglued connector end (`not established`) |
   | msg | message thread text; attachment inventory and payloads under `resources/msg_attachment_harvest.py` | **attachment contents until each is recursed through its lane**; message body formatting (RTF/HTML), recipients and headers, by-reference attachment data, OLE storage attachments, S/MIME part contents |
   | docx | text + tables; under `resources/docx_text_capture.py` paragraph style ids, tracked changes read as accepted, cell grid column, span and merge state | **embedded images/figures, text boxes, headers, footers, footnotes, comments, list numbering labels, equations, nested tables**; a vertical-merge continuation cell with no restart cell of the same span above (`not established`) |
   | pdf | text layer; under `resources/pdf_text_capture.py` lines per page in content order, ToUnicode and WinAnsi decoding, FlateDecode streams | **images/figures/scanned regions, reading order on the page, form XObject, annotation and form-field text, Differences encodings, compressed object streams (refused)**; a line in a font without ToUnicode other than a WinAnsi or unspecified simple font (`not established`) |
   | solver **output listing** (ASCII) | result tables in the text block | nothing if it *is* a listing — but **a same-extension file may be a run-script** (report-definition that generates results elsewhere); classify by first lines, not suffix |
   | solver export (`.dat`/`.txt`) | parsed values **if** plain ASCII | **UTF-16 / binary exports** read as binary (NUL bytes) — needs an encoding probe + transcode before any text lane touches it |
   | bare-geometry point file (`x y z`) | the point coordinates | **units / datum / sign convention** (not in-band) → resolve to a sidecar before promoting past `partial` |
   | KML | geospatial text (placemarks, tracks) | **a `.kmz` is zipped** — needs unzip first; and the name (e.g. "course") may misstate what the geometry is |

   (These are losses of *this lane*, not of the libraries — openpyxl can read
   formulas, extract-msg can read attachments, etc.; a richer lane recovers them.)

   Two richer lanes are now **validated** (pilot campaign, independently
   verified): **xlsx formulas** — a second `data_only=False` load emits a
   per-sheet formulas CSV only where formulas exist, and
   `resources/xlsx_formula_capture.py` does the same with no third-party reader
   and adds the chart-series references, so the plotted ranges are recorded too
   (`tests/test_xlsx_formula_capture.py` pins both against synthetic OOXML
   fixtures); and **msg attachments** —
   inventory-then-recurse per GP-40: every attachment recorded
   (name + sha256 + size) in the parent extract, format-lane attachments
   recursed through the same extractors as `<parent>__att-<slug>.*`, images
   inventory-only. Treat a container format (email) as a distinct ledger row:
   its lane is not complete until nested content is accounted for.

3. **Provenance on every value.** Each extracted value carries
   `corpus-relative-path + sha256` (the source pointer). Raw binary never
   committed — derived text/CSV + pointer only.
4. **Flag the gap as backlog, not done.** A page whose lost layer is where the
   value lives (e.g. an xlsx that is a calculation tool → formulas lost; a pptx
   that is engineering plots → diagrams lost) is marked
   `completeness: partial` and queued for a richer lane (formula-graph extraction,
   image/diagram capture, attachment harvesting), not silently shipped as
   complete.
5. **Carry epic-level wave fields for ACE batches.** For ACE ingestion waves,
   the ledger row also records `method_issue`, `skill_group`,
   `expected_useful_ingestion_range`, `% ingested success`, `difficulty_rank`,
   `review_status`, and `implementation_ready`. `% ingested success` uses
   `successful_routed_items / eligible_candidate_items * 100`; hard exclusions
   are reported separately as `% excluded`.
6. **For ACE wave 2 / issue #53, keep classifier rows non-durable.** The
   spreadsheet/CSV validator may classify `csv_table`, `delimited_table`,
   `ragged_delimited`, `data_workbook`, `calculation_workbook`,
   `report_workbook`, and `excluded_workbook`, but target paths, retrieval
   metadata, lifecycle state, persistent metrics, and private sidecars belong to
   the #61 durable-output workflow and must not be smuggled into #53 rows.

## Verification
- Every extracted page declares a coverage ledger naming the lane's known loss;
  a reviewer rejects a page that omits it (a frontmatter-field validator is the
  L2 hardening to add — the pilot campaign enforced this by review, not yet a check).
- No host mount path appears in any committed file (the corpus root is an env
  var); grep the diff to confirm.
- Every value has a `corpus-relative-path + sha256` pointer; raw binary absent.
- ACE wave ledgers include method issue, skill group, expected useful ingestion
  range, `% ingested success`, difficulty rank, review status, and
  implementation readiness.
- The xlsx formula and chart capture is checked by
  `python3 -m unittest tests.test_xlsx_formula_capture`: every reported value is
  read from a package part, and the result carries the file sha256, the
  corpus-relative path when a root is given, and the lane's remaining known loss.
- The msg attachment harvest is checked by
  `python3 -m unittest tests.test_msg_attachment_harvest` against synthetic
  compound files: names, methods, sizes and sha256 read from the streams, an
  embedded message recursed, by-reference data `not established`, and no
  attachment name able to write outside the extract directory.
- Correctness against a hand-written answer is scored by
  `resources/gold_set_score.py --gold <expected.json> --xlsx <workbook>`:
  value precision (matched over values the lane stated) and value recall
  (matched over expected values); a lane's own `not established` counts as a
  recall miss, not a wrong value, and a zero denominator is reported as not
  established. The first gold case, `gold/xlsx-formula-synthetic-01/`, is a
  synthetic workbook built byte-for-byte by `build_workbook.py` with seven
  formulas written by hand in `expected.json`. The xlsx formula lane scores
  precision 1.000 and recall 1.000 (7 of 7) on it. The two shared-formula
  followers are translated from their master; before that the lane abstained
  on them and scored 5 of 7. `python3 -m unittest tests.test_gold_set_score`
  pins the scorer and that result. The second gold case,
  `gold/pptx-diagram-synthetic-01/`, is a synthetic two-slide deck built
  byte-for-byte by `build_deck.py`, scored with `--pptx <deck>`: two connectors,
  three chart points and two notes paragraphs, written by hand in
  `expected.json`. The pptx diagram, chart and notes lane scores precision
  1.000 and recall 0.857 (6 of 7) on it: the connector drawn up to a box but not
  glued to it is the measured loss. The third gold case,
  `gold/msg-attachment-synthetic-01/`, is a synthetic message built
  byte-for-byte by `build_message.py`, scored with `--msg <message>`: name,
  method, routing, size and sha256 of six attachments (one inside an embedded
  message), 26 values written by hand in `expected.json` with digests from
  `sha256sum`. The msg attachment-harvest lane scores precision 1.000 and recall
  1.000 (26 of 26) on it. The attachment with no file extension and MIME type
  `application/pdf` is routed to the pdf lane by its MIME type, and the record
  states `route_basis: mime type`. Before that fallback the lane routed by
  extension only and scored 25 of 26. The fourth gold case,
  `gold/docx-text-table-synthetic-01/`, is a synthetic document built
  byte-for-byte by `build_document.py`, scored with `--docx <document>`: five
  body paragraphs (one split over runs, one with a tab, one with a tracked
  change) and eleven cells of a table with a column span and a vertical merge,
  16 values written by hand in `expected.json`. The docx text and table lane
  scores precision 1.000 and recall 1.000 (16 of 16) on it. The cell that
  continues the vertical merge reads the restart cell's text; before that the
  lane abstained there and scored 15 of 16. python-docx 1.2.0 read the
  same document as "Status: " for the tracked-change paragraph (the inserted
  run dropped) and repeated the merged and spanned cells; it is not scored here.
  The fifth gold case, `gold/pdf-text-synthetic-01/`, is a synthetic two-page
  pdf built byte-for-byte by `build_pdf.py`, scored with `--pdf <file>`: seven
  lines written by hand in `expected.json`, with a `TJ` line split by kerning,
  word spaces as `TJ` adjustments, the `'` operator, escaped parentheses, a
  FlateDecode page, a ToUnicode CMap and a Type 3 font whose glyphs the file
  draws, with no ToUnicode CMap. The pdf
  text-layer lane (`resources/pdf_text_capture.py`, standard library only)
  scores precision 1.000 and recall 0.857 (6 of 7) on it: the line drawn in
  the Type 3 font with no ToUnicode CMap is the measured loss. poppler
  `pdftotext` read the same line as the control characters U+0001 to U+0004
  (a wrong value, not an abstention); it is not scored here. Cases drawn from cleared real documents
  are not yet built.
- Each lane is rated by `resources/lane_maturity.py` (`--markdown` for the
  table) on fidelity (gold-case precision), completeness (gold-case recall plus
  the lane's own `KNOWN_LOSS`), verification (a unit-test module and a scored
  gold case) and reproducibility (the gold source built twice gives the same
  sha256, and the lane run twice gives the same capture). The numbers are
  recomputed from the gold cases on every run. Level 0 is not established,
  level 1 is synthetic gold cases only, and level 2 needs at least one gold case
  from a cleared real document. On main every lane is at level 1 on all four
  dimensions, so no lane is trusted for real documents yet; the missing
  evidence is a cleared real-document gold case per lane.
  `python3 -m unittest tests.test_lane_maturity` pins that no lane is rated
  above its evidence.
- The regression corpus is `gold/regression-baseline.json`: the matched,
  wrong, extra and missing counts each lane gave on each gold case.
  `resources/gold_regression.py` re-scores every gold case and exits 1 when a
  case lost a value, gained a wrong or extra value, was removed, was added
  without a baseline row, or had its `expected.json` edited. An improvement
  passes and asks for `--update`; changed source bytes alone are reported, not
  failed, because byte-identical builds across Python versions and platforms
  are not established. `python3 -m unittest tests.test_gold_regression` pins
  the baseline to the scorer results.
- CSV/delimited ACE wave-2 fixtures pass
  `uv run python scripts/validate_ace_wave2_spreadsheet_csv.py` and carry a
  convention sidecar before numeric engineering data is considered usable.

## Cleanup
- Raw binary stays in the temp/off-repo location; only derived parts + pointers
  persist. Manifests are not committed as corpus content.

## Incident appendix
| Rule | Why |
|---|---|
| Coverage ledger is mandatory | A faithful text extract silently hid that xlsx formulas / pptx diagrams / msg attachments were never captured |
| xlsx data_only loses formulas | Computed values ≠ the calculation; the formula layer is usually why the file exists |
| Chart series are a reference, not a picture | The `<c:ser>` cell references say which ranges were plotted; capturing them keeps the plotted claim traceable to cells without reading the image |
| pptx loses diagrams/plots | The engineering content is often the drawn figure, not the slide text |
| Corpus root via env var | No host mount path is ever committed; the corpus is relocatable and private |
| Partial ≠ done | A page whose lost layer holds the value goes to the richer-lane backlog, not the trusted set |
| ACE wave status fields travel with the ledger | Epic coordination needs expected yield, difficulty, review state, and implementation readiness beside the format-loss facts |
