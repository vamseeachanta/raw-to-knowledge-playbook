# Pilot proposal: can a newer extractor clear the table re-parse backlog?

**Recommendation: run Docling and `find_tables(refine=True)` against the
current `find_tables()` output on 120 backlog tables before any bulk
re-parse.** Docling has the strongest published evidence of the candidates
([doc 12 benchmark block](../12-tooling-landscape.md#born-digital-pdf-extractor-benchmark-2026-12)).
The `refine` option costs nothing to try, because the tool is already in use.
No published test covers engineering-standards tables, so the pilot decides.

This page is a plan. It reports no pilot results. It comes from
[issue #2](https://github.com/vamseeachanta/raw-to-knowledge-playbook/issues/2).

## What the pilot tests

| Arm | Why it is included | License |
|---|---|---|
| A. `find_tables()`, current settings | Baseline: this produced the backlog | AGPL-3.0, internal use only |
| B. `find_tables(refine=True)` | New option that splits over-merged rows and columns and rebuilds merged cells and header rows. Off by default | AGPL-3.0, internal use only |
| C. Docling, default table model | Beat `find_tables()` on all four independent datasets | MIT |
| D. Camelot lattice, ruled tables only | Scored 0.68 against 0.62 for `find_tables()` on bordered, Word-typeset tables | MIT |

gmft is left out of the first round: it has no published benchmark, and its
author lists merged cells as a known failure.

## Which tables to sample

Use the verification queue described in
[doc 20](../20-measured-outcomes.md#reproducing-these-statistics). It has one
row per table and two status columns:

- `parse_status` is `provisional`, `verified` or `rejected`
- `structural_status` is `ok`, `flagged` or `no-csv`

The `deferred` label in [doc 07](../07-data-governance.md) is a trust label for
the re-parse backlog. It is not a value of either column, so the query selects
the backlog from the columns that exist:

| Group | Rows to select | Population in doc 20 | Sample |
|---|---|--:|--:|
| 1. Damaged structure | `structural_status = 'flagged'` and `parse_status = 'provisional'` | Part of 7,629 flagged | 60 |
| 2. Recoverable rejects | `parse_status = 'rejected'` with defect class A2, A4, A5 or A6 ([doc 04](../04-failure-modes.md)) | Part of 1,068 rejected | 30 |
| 3. Nothing extracted | `structural_status = 'no-csv'` and the caption says "Table" | Part of 4,095 no-csv | 30 |

Within each group, rank by numeric density (GP-06) and take tables from at
least ten source documents. Record the sample list before running any arm.

## How to run it

1. Run all arms on the same source pages. Write each result as a new
   `provisional` queue row at level L2 (GP-11). Never overwrite the old row.
2. Hide the arm name from the verifier. Check every output cell by cell
   against the rendered page, as in [doc 03](../03-verification-playbook.md).
3. Process one domain at a time (GP-08).
4. Record the verdict, the defect class, and the seconds of machine time.

No arm gets a trust discount. An output is `verified` only through the doc 03
decision tree.

## What decides the result

| Measure | Adopt the arm if |
|---|---|
| Verified yield per table, same tables as the baseline | At least 15 percentage points above arm A in group 1 |
| Defect classes A2 to A6 | Fewer in total, and no single class more than doubles |
| New defects | No wrong number in a table whose old extraction was right |
| Cost | Vision checks per verified table go down |

The 15-point threshold is a planning value, not a published one. With 60
paired tables, a smaller gain could be chance. If no arm passes, keep
`find_tables()` and spend the effort on verification.

## Verification yield: how 5 to 7 per 12 compares (RQ5)

No published figure was found for human-checked yield per batch, so our rate
has no outside comparison. Two related results bear on how batches are chosen:

- On business-document tables, model confidence correlated weakly with true
  extraction quality (r = 0.22). A score that also used structural checks
  reached r = 0.80
  ([arXiv 2506.14568](https://arxiv.org/abs/2506.14568), authors' figures).
  This supports our order: structural triage first, density ranking second.
- On invoice and form fields, a score calibrated on labelled data approved 49%
  to 72% of fields without review at a set error limit
  ([arXiv 2609.20110](https://arxiv.org/abs/2609.20110), authors' figures).
  Those are single fields, not tables. It would need labelled standards tables
  first, and the pilot's verdicts can supply them.

## Watermarks and overlays (RQ3)

GP-03 removes rotated Form XObjects. It does not touch a watermark stored as a
picture. No published test was found of how removing such a picture changes
table extraction.

One trap is documented. PyMuPDF's `delete_image()` replaces the image
everywhere in the file, not only on the current page
([PyMuPDF documentation](https://github.com/pymupdf/PyMuPDF/blob/main/docs/classes/page/images.rst)).
Before deleting a repeated image, list every page that uses it and confirm it
carries no content. Do not use generative image clean-up on numeric tables: it
can redraw digits.

## Equations (RQ4)

**Defer an equation lane.** Text-layer tools return Unicode characters, not
LaTeX. Open vision models do better: olmOCR 2 passes 83.0% of its math tests on
arXiv papers and 82.3% on old scanned math
([arXiv 2510.19817](https://arxiv.org/abs/2510.19817), authors' figures). The
usual automatic score for formulas is itself weak: it correlated at only
r = 0.34 with human judgement
([arXiv 2512.09874](https://arxiv.org/abs/2512.09874)).

For now, store an image crop of the equation with its clause number, and mark
any LaTeX `provisional`. Reopen the question when a user needs to compute from
an extracted equation.

## Candidate good practices

These are proposals. They get GP numbers only after the pilot
([CONTRIBUTING](https://github.com/vamseeachanta/raw-to-knowledge-playbook/blob/main/CONTRIBUTING.md), rule 1).

- **Candidate: trace a tool's accuracy figure to its test set before quoting
  it.** Why: doc 12 carried a 97.9% accuracy figure for Docling that came from
  one table of 48 entries. Apply: record metric, dataset, sample size and who
  ran the test next to every figure.
- **Candidate: re-test the current tool with its new options before replacing
  it.** Why: `find_tables()` gained a merged-cell and header option that is off
  by default. Apply: give the incumbent its own arm in every tool pilot.
- **Candidate: list all uses of a repeated image before stripping it as a
  watermark.** Why: the delete call acts on the whole file. Apply: compare the
  page list of the image with the pages that show the watermark.

*Snapshot 2026-12. Re-check licenses and versions before running the pilot.*
