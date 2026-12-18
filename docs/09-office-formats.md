# Office Formats: Excel, Word, PowerPoint — Ingesting Logic and Format, Not Just Content

PDF ingestion (docs 01–04) deals with **frozen** documents: the only thing
to extract is content. Office formats are **live artifacts** — they carry
three separable kinds of value, and a pipeline that only extracts "the text"
throws away most of it:

| Dimension | What it is | Where it lives |
|---|---|---|
| **D1 — Content** | Data values, prose, results | Cell values, paragraphs, slide text |
| **D2 — Logic** | The calculation itself | Excel formulas, named ranges, cross-sheet dependency graphs, VBA/macros |
| **D3 — Format** | The reporting concept | Workbook layout conventions, Word styles/templates, deck narrative structure, chart designs |

The extraction *levels* (L0–L5 in
[01-document-taxonomy.md](01-document-taxonomy.md)) still apply, but each
dimension climbs the ladder separately. A workbook can be L1 on content
(values dumped) while its logic is still L0 (formulas never captured) — and
the logic is usually why the file exists.

---

## Excel workbooks (the calculation lane)

The most valuable and most mature lane. Observed corpus: thousands of legacy
engineering-calculation workbooks (one inventory: 4,125 files concentrated
in three analysis domains), each a *de facto* validated calculation tool.

### Pipeline: discovery → triage → extraction → code → round-trip

```
1. INVENTORY   auto-scan every workbook (openpyxl-class tooling):
               sheet names, dimensions, formula counts, function
               histogram, cross-sheet references
2. TIER        rank by priority (P0–P2) × complexity tier (1–6);
               budget extraction effort per tier
3. EXTRACT     formulas + named ranges + input blocks + worked examples
4. COMPRESS    detect row/column repetition patterns → emit loops,
               not cell-by-cell transliterations (observed 2.5×–44×
               compression of formula count to code lines)
5. PORT        generate code in the target library, with tests
6. ROUND-TRIP  every code artifact records its source workbook
               (workbook → code mapping is the provenance chain)
```

### Excel-specific rules (all incident-backed)

**Cached values are not ground truth.** A workbook saved without
recalculation carries stale or missing cached results. For test oracles,
classify each cell — `cached_ok` / `cached_missing` / `cached_suspect` —
and emit assertions only for `cached_ok` cells. Blindly asserting cached
values makes TDD against the workbook infeasible.

**Extract the algorithm, not the cells.** A formula region that repeats
down 500 rows is one loop, not 500 expressions. Pattern detection before
code generation is what makes conversion tractable (and is also the right
*scope estimator*: compression ratio predicts conversion effort).

**Wire extractions into live code before extracting more.** A pipeline that
extracted 656K+ formulas from just 6 workbooks produced stubs that sat
unintegrated — extraction outpaces integration by orders of magnitude.
Highest ROI is always: integrate what's extracted, *then* widen the funnel.

**Strip client context; keep methodology.** Legacy workbooks mix validated
engineering logic with client-confidential data. The extraction target is
the *generic* methodology: equations, input ranges, validation cases,
worked examples (which become TDD fixtures for the ported code). Client
identifiers, project names, and proprietary data never leave the boundary;
a deny-list scan runs before anything is archived. Never copy the raw
workbook forward — only the distilled logic.

**Expect format variation within one source family.** Even a single tool's
exports can use two different XLSX layouts (block-structured matrices vs
flat tables) requiring dual-path parsing. Probe the structure; don't assume.

### ACE wave-2 workbook classes

For [#53](https://github.com/vamseeachanta/raw-to-knowledge-playbook/issues/53),
the workbook canary keeps its original classes (`data`, `calculation`, `mixed`,
`guarded`, `unsupported`) and emits a separate ACE-facing `workbook_class`:

| Inventory evidence | ACE class | Rule |
|---|---|---|
| Data-only `.xlsx` tables/ranges | `data_workbook` | Parser output still needs range/table proof and known-loss notes. |
| Formulas, named ranges, or mixed tables/formulas | `calculation_workbook` | Cached values are evidence only; success requires input contract, code/evaluator artifact, and independent output proof. |
| Chart-heavy workbook evidence without a formula proof lane | `report_workbook` | Metadata-only until a report/figure lane verifies the reporting concept. |
| Protected, unsupported legacy/binary formats, macro-dependent, or external-link-dependent logic | `excluded_workbook` | Defer or exclude until an approved adapter/static-analysis issue lands. |

`workbook_class` is not a route target. Routing still uses the #65 route enum
(`metadata_only`, `excluded_no_ingest`, `private_sidecar`, `public_llm_wiki`)
after public/private and durable-output gates pass. `.xls`, `.xlsb`, and `.ods`
are metadata-only/deferred in #53; `.xlsm` macro presence and external links are
inventory facts, not executable evidence.

### What "verified" means for a calculation

The vision-verification model from PDFs translates as:

| PDF lane | Excel lane |
|---|---|
| Render page ↔ CSV cell-by-cell | Re-execute ported code ↔ workbook outputs on `cached_ok` cells |
| `verified` table | Calculation reproduces workbook results across worked examples |
| Defect-classed `deferred` | Formula regions pending macro/VBA or circular-reference handling |

### How to test a ported calculation (checked 2026-12)

This section answers
[issue #5](https://github.com/vamseeachanta/raw-to-knowledge-playbook/issues/5).
License and release facts for each evaluator are in
[doc 12, Lane 4](12-tooling-landscape.md#excel-formula-evaluators-2026-12).

**Use two independent sources of expected values, and never let the model that
wrote the port supply them.** Cached cell values show what the workbook last
held. A recalculation engine shows what the formulas give for new inputs. They
fail in different ways.

| Step | What to do | Why |
|---|---|---|
| 1. Refresh | Recalculate a copy in a spreadsheet program. In LibreOffice set *Recalculation on File Load* to *Always*; *Recalculate Hard* forces every formula | A library that edits a file leaves old results in it ([Apache POI](https://poi.apache.org/components/spreadsheet/eval.html)) |
| 2. Classify | Compare old and refreshed values. Mark each cell `cached_ok`, `cached_missing` or `cached_suspect` (GP-28) | Only `cached_ok` cells may feed an assertion |
| 3. Vary | Change inputs inside their valid range, recalculate in the engine, and compare with the port | One saved state cannot show an unused branch |
| 4. Perturb | Check properties that must hold: units scale, a load of zero gives zero stress, a thicker wall gives lower stress | Catches errors that both the workbook and the port share |
| 5. Disagree | If engine and cache differ, stop. Find out which is wrong before testing the port | A wrong oracle passes a wrong port |

**Read these workbook features before porting.** Each one changes results
without an error message:

| Feature | What goes wrong | What to record |
|---|---|---|
| Circular references | Excel's iteration is off by default. When on, it stops at 100 rounds or a change below 0.001 ([Microsoft](https://support.microsoft.com/en-us/office/remove-or-allow-a-circular-reference-8540bd0f-6e97-4483-bcf7-1b49cd50d123)). A port with another limit gives another answer | Iteration on or off, round limit, tolerance |
| Volatile functions | `NOW`, `TODAY`, `RANDBETWEEN`, `OFFSET`, `INDIRECT` and, for some arguments, `CELL` and `INFO` recalculate every time ([Microsoft](https://learn.microsoft.com/en-us/office/client-developer/excel/excel-recalculation)). `OFFSET` and `INDIRECT` also hide dependencies from a formula reader | Cells that use them; replace with explicit inputs |
| Dynamic arrays | One formula fills neighbouring cells with a range whose size can change ([Microsoft](https://support.microsoft.com/en-us/office/dynamic-array-formulas-and-spilled-array-behavior-205c6b06-03ba-4151-89a1-87a7eb36e531)). Engine support is partial | Spill ranges and their size rule |
| Named ranges | A name can point to a relative address or a formula, not only a fixed cell | Every name with its full definition |
| Macros | A cell value may come from VBA, so no formula explains it | Macro source, the cells it writes, and its trigger |

**Macros.** `olevba` extracts the source but does not translate it. No published
study of moving VBA to Python was found. Treat each macro as a small port of
its own: list what it reads and writes, record input and output cases by
running the workbook, then write and test the replacement.

**Model-written ports.** No published test was found that measures how
faithfully a language model turns a workbook into code. The nearest test asks
models to edit spreadsheets; in 2024 the best model solved about 15% of tasks
when every test case had to pass
([SpreadsheetBench](https://arxiv.org/abs/2406.14991)). Models have improved
since. The lesson that lasts is the scoring: run the code against hidden cases.

1. One model writes the port. It does not see the expected outputs.
2. The expected outputs come from the cache and the engine, never from a model.
3. A port passes only when every case passes. Report the share of formula
   regions covered.

**How common are errors in the source workbooks?** Common enough that matching
the workbook is not the same as being right. Close inspections found errors in
94% of 85 working spreadsheets
([Panko 2015](https://arxiv.org/abs/1602.02601)). Lighter audits found them in
24% of 367 ([Panko 2000](https://arxiv.org/abs/0802.3457)). When a port exposes
a fault in the workbook, report it and keep both results.

**Candidate practices** (no GP number until a pilot):

- *Vary the inputs, not only the cells.* Test a port on recalculated cases as
  well as on the saved state.
- *Record iteration settings with the formulas.* A circular workbook is not
  reproducible without its round limit and tolerance.

---

## Word documents (the report lane)

Word documents in an engineering ecosystem are mostly **reports and
specifications** — prose plus embedded tables, with the *format* (section
structure, style conventions) often as reusable as the content.

- **Content (D1):** DOCX is a ZIP of XML — when a parsing library isn't
  available in the environment, stdlib `zipfile` + XML parsing of
  `word/document.xml` extracts paragraphs/runs with zero added
  dependencies. Tables extract more reliably than from PDF (they're
  explicit XML structures, not detected regions) — but still enter as
  provisional.
- **Logic (D2):** rare (embedded OLE/Excel objects — route those to the
  Excel lane).
- **Format (D3):** heading hierarchy, caption conventions, and boilerplate
  sections constitute a *report template* — extract once per document
  family and store as a reporting-concept page, so generated reports can
  target the same shape.
- Track changes / comments are content too: they record engineering
  decisions. Capture or consciously discard them — never silently lose
  them.

## PowerPoint decks (the reporting-concepts lane)

Decks carry the least verbatim data and the most **distilled reporting
concepts**: what gets summarized, in what order, with what visuals. This
lane is the least mature in our practice — treat the guidance below as
design intent pending field validation (per
[CONTRIBUTING.md](https://github.com/vamseeachanta/raw-to-knowledge-playbook/blob/main/CONTRIBUTING.md), it graduates to a GP only with
evidence).

- **Content (D1):** slide text + speaker notes (notes often contain the
  real explanation); tables on slides are usually pasted images → route to
  the vision lane, same as PDF figures.
- **Format (D3) is the prize:** the narrative skeleton (problem → method →
  results → recommendation), the chart types chosen per result kind, and
  the summary-table layouts are reusable *reporting templates*. Extract
  them as named report concepts, not as one-off slide dumps.
- Junk filter applies double: most decks are presentation-of-record;
  ingest the few that define how results should be communicated.

---

## Updated type × dimension × method map

| Source | D1 content | D2 logic | D3 format | Method |
|---|---|---|---|---|
| Excel calc workbook | values (low value alone) | **primary target** — formula graph → code + tests | layout conventions for calc reports | Iterative: inventory → tier → convert; serialize integration with extraction |
| Excel data export | **primary target** | n/a | dual-path parse variants | Single-shot per format family, then automate |
| Word report/spec | prose + explicit tables | embedded objects → Excel lane | **report template** (extract once per family) | Single-shot per family |
| PowerPoint deck | notes + key claims | n/a | **reporting concepts** (narrative + visuals) | Single-shot, highly selective |
| PDF (docs 01–04) | text + tables | n/a | n/a | Iterative campaign |
| CSV / delimited / solver files ([doc 10](10-structured-data-and-model-files.md)) | values + results | solver decks → config | per-producer layouts | Per-format-family parsers, auto-detected |

The common thread with the PDF lane is unchanged: **deterministic tools
extract; everything enters provisional; verification re-derives the result
from the source** (re-execution for logic, vision for values, human review
for format concepts).
