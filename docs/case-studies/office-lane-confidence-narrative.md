# Confidence narrative: the office-conversion lane, then and now

> Part of the confidence program in
> [issue #33](https://github.com/vamseeachanta/raw-to-knowledge-playbook/issues/33).
> This page records the maturity delta: what the lane could not do, what the
> verify loop found, and what the gold-set scorer and the regression corpus
> catch now. Every number here is either rerunnable from this repository or
> marked as a private measurement.

## Answer

On the public synthetic gold set, all five office lanes state no wrong value
(precision 1.000) and lose at most 2 of 7 expected values. No lane is trusted
for real documents yet: each is at level 1 of 2 on the
[`lane_maturity.py`](https://github.com/vamseeachanta/raw-to-knowledge-playbook/blob/main/skills/format-coverage-ledger/resources/lane_maturity.py)
rubric, because level 2 needs a gold case from a cleared real document and the
corpus holds synthetic cases only.

## Then: the text-only lanes

The issue record describes the starting point.

- Each office format went through one text or CSV lane: docx to text, xlsx to
  one CSV per sheet with cached values only, msg to a text thread, pdf to text,
  pptx to slide-shape text.
- The completeness audit
  ([format coverage audit](format-coverage-audit.md)) measured a mean
  Ingestion Completeness Score of 63.8 % over 53 private documents. xlsx and
  pptx both averaged 56.3 %; diagram-built decks scored 28 to 56 % and
  formula-and-chart workbooks 42 to 48 %. Formulas, charts, speaker notes and
  msg attachments were dropped.
- The independent second pass (`source-extract-fidelity`) found a real defect
  in about 6 of 7 batches. Per the issue, the defect was always prose claiming
  more than the extract held, never a bad extraction. The classes it flagged
  were dropped table rows, an "identical across all N" overclaim, a cost figure
  presented as a quotation, a reordered clause and a derived value presented as
  quoted (catalogued under sections A and F of
  [doc 04](../04-failure-modes.md)).
- Fidelity was checked (extract against binary); correctness against a
  hand-graded answer was not measured.

## What changed

| Step | Pull request | Effect on the lane |
|---|---|---|
| Learnings from the first verify rounds | #35 | `adversarial-verify-loop` skill; doc 04 closures |
| Native pptx chart values, SmartArt text, notes | #81 | part of the diagram loss removed without a vision model |
| xlsx formula and chart-series capture | #91 | formulas and series references kept, remaining loss declared |
| msg attachment harvest | #92, #97 | every attachment inventoried and routed; no-extension attachments route by MIME type |
| pptx shapes, connectors, groups, notes | #93 | connector glue resolved to shape names |
| Gold-set scorer and five gold cases | #94, #95, #96, #98, #99, #100 | value precision and recall against hand-written expectations |
| Per-lane maturity rubric | #101, #102 | four dimensions rated from rerunnable evidence |
| Regression corpus with a committed baseline | #103 | a lost value fails instead of passing unseen |

## Now: measured on the public gold set

| Lane | Gold case | Matched | Precision | Measured loss |
|---|---|---|---|---|
| `xlsx-formula-chart` | `xlsx-formula-synthetic-01` | 7 of 7 | 1.000 | none on this case; a follower whose master the translator does not fully read is stated as not established |
| `pptx-diagram-chart-notes` | `pptx-diagram-synthetic-01` | 6 of 7 | 1.000 | a connector drawn to a box but not glued to it |
| `msg-attachment-harvest` | `msg-attachment-synthetic-01` | 26 of 26 | 1.000 | none on this case; size and sha256 of a by-reference attachment are stated as not established |
| `docx-text-tables` | `docx-text-table-synthetic-01` | 16 of 16 | 1.000 | none on this case; a vertical-merge continuation cell with no restart cell of the same span above is stated as not established |
| `pdf-text-layer` | `pdf-text-synthetic-01` | 6 of 7 | 1.000 | a line in a composite font with no ToUnicode CMap |

Each lost value is abstained, not guessed: the lane states that it does not
know rather than stating a wrong value. The counts are those of
[`regression-baseline.json`](https://github.com/vamseeachanta/raw-to-knowledge-playbook/blob/main/skills/format-coverage-ledger/gold/regression-baseline.json);
`tests/test_confidence_narrative.py` fails if this table and the baseline differ.

Rerun from the repository root:

```sh
python3 skills/format-coverage-ledger/resources/lane_maturity.py --markdown
python3 skills/format-coverage-ledger/resources/gold_regression.py
```

## What the verify loop catches now

The checks that were conventions are now executable:

- `gold_regression.py` exits 1 when a lane loses a matched value, gains a wrong,
  extra or missing item, when a gold case is removed or added without a
  baseline update, or when a case's `expected.json` is edited.
- `lane_maturity.py` rates fidelity, completeness, verification and
  reproducibility per lane. Reproducibility requires two builds of each gold
  source and two captures to be byte-identical within one environment.
- The adversarial verify loop still checks prose against the extract. Its
  findings in the first batches are the classes listed above; on the gold set
  the scorer now measures the extract itself against an expected answer.

## Private measurements

The June 2026 acceptance check on the issue reports a confidence matrix from
the private wiki: precision and recall of 1.000 / 1.000 for xlsx data, pptx
text and msg; 0.963 / 0.963 for xlsx formulas; 1.000 / 0.957 for docx; and
0.993 / 0.997 for text-born pdf. Those figures come from private documents and
private oracle runs. They are not reproducible from this repository, and this
page does not use them to rate a lane.

## Not established

- Scores on real office files in this repository: no cleared real document is
  held as a gold case.
- Level 2 thresholds for fidelity and completeness: owner decision.
- Hard enforcement of the verify gate on private repositories: owner decision.
- Drawn diagrams and pasted pictures in decks: they need the vision pass, which
  has no gold case.
- Byte-identical builds across Python versions and platforms.
