# Structured Data & Analysis-Model Files: CSV, Delimited, Solver ASCII Formats

Beyond documents (PDF, docs 01–04) and live Office artifacts (doc 09), an
engineering ecosystem holds a third population: **machine-oriented text
files** — CSVs and delimited exports, and the ASCII input/output files of
analysis solvers (hydrodynamics, structural, FEA, CFD packages). They look
like the easiest sources ("it's already structured!") and that assumption is
exactly what makes them dangerous: every failure mode in this lane is
*silent*.

> See also: [structured-data / geospatial coverage sweep](case-studies/structured-data-geospatial-coverage-sweep.md)
> — extends the format-coverage idea across solver, structured, and
> geospatial sources.

In the D1/D2/D3 dimension model ([doc 09](09-office-formats.md)):

| Source | D1 content | D2 logic | D3 format |
|---|---|---|---|
| CSV / delimited file | **primary** — but conventions (units, signs) live outside the file | n/a | column-layout conventions per producer |
| Solver **input** deck | parameters | **primary** — the model definition *is* engineering decisions | card/keyword layout per solver |
| Solver **output** listing/export | **primary** — results | n/a | block-marked text structure per solver/version |

---

## 1. CSV and delimited files

"Structured" is a claim, not a property. Verify it at ingestion:

### Dialect and integrity probing (before any parse)

- **Probe the dialect**: delimiter, quoting, encoding, line endings. Mixed
  CRLF/LF within one file is real (see failure B3) and naive text-mode I/O
  silently rewrites it.
- **Solver "ASCII" is often not ASCII — probe the encoding explicitly.** A
  modern hydrodynamics-workbench export carrying a `.dat` extension read as
  *binary* — embedded NUL bytes / UTF-16 — and tripped a text tool's binary
  guard, while a hand-written deck of the very same solver was plain ASCII.
  Add an encoding probe (BOM / UTF-16 / NUL detection) to this step,
  transcode before parsing, and record the source encoding in the provenance
  sidecar. A whole-file binary classification that comes back identical at
  several offsets is the tell that you have a tool-generated export, not a
  hand-edited deck.
- **Validate field-count per row against the header at ingestion.** Extra
  delimiters in a value silently shift every downstream column for that row
  — the file still parses, the data is garbage.
- **Never invent ad-hoc delimited formats in shell.** A pipe-delimited row
  format corrupted silently the first time user content contained a `|`.
  Use a real CSV writer/reader (proper quoting) for generation and parsing;
  for shell-side state, use keyed structures instead of delimited strings.

### Content validation (not count validation)

Validators that compare only row counts pass files that are wrong: a
header-only CSV paired with a non-empty sibling artifact sailed through a
row-count check in production. **Compare cell contents or deterministic
row hashes**, never just shapes.

### Conventions are data — capture them as provenance

A physics CSV with a negative lever-arm column and positive force column
produces flipped-sign moments downstream. That was *intentional notation*,
not a defect — but nothing in the file says so. Every ingested dataset
carries a sidecar provenance record: units per column, sign conventions,
coordinate frames, and any producer quirks. A convention that lives only in
the original author's head becomes a "bug report" later.

### Schema and type inference: what a tool can tell you (checked 2026-12)

This block and the four after it answer
[issue #6](https://github.com/vamseeachanta/raw-to-knowledge-playbook/issues/6).

| Step | How good is it? | Rule |
|---|---|---|
| Delimiter and quoting | Strong. CleverCSV found the full dialect in 97% of real files; 93.8% on the harder of its two sets ([paper](https://arxiv.org/abs/1811.11242), authors' figures) | Automate, then check field counts |
| Header row | Weak. In an independent test of 16 systems, none handled several header rows or a preamble ([Pollock, 2023](https://www.vldb.org/pvldb/vol16/p1870-vitagliano.pdf)) | State the header row in the sidecar. Do not guess it silently |
| Column type | Fair on web tables. No test was found on engineering exports | Treat as provisional until reviewed |
| Units | No accuracy figure was found for reading units out of column names. Pint can parse a clean unit string | A person confirms every unit |

### The sidecar standard: Frictionless by default

**Use a Frictionless Table Schema file next to each dataset, and add our own
fields for unit, sign and frame.** None of the three common standards has a
built-in field for them.

| Standard | Unit, sign, frame | Tools | Use it when |
|---|---|---|---|
| **Frictionless Table Schema / Data Package** | None built in. Only free text and an optional class link ([spec](https://datapackage.org/standard/table-schema/)) | Maintained Python validator, MIT license, release 2026-10 | Default |
| **CSVW** (W3C, 2015) | Not part of the model; the spec suggests notes or linked definitions ([spec](https://www.w3.org/TR/tabular-data-model/)) | Few: the W3C working repository is archived | A linked-data consumer asks for it |
| **Parquet footer** | None. Free key/value text, checked by nobody ([format](https://github.com/apache/parquet-format/blob/master/src/main/thrift/parquet.thrift)) | Very good | Storage. Keep the sidecar as well |

### Declaring physical conventions: follow the CF model

The climate community solved this for its own files. In the
[CF Conventions](https://cfconventions.org/Data/cf-conventions/cf-conventions-1.11/cf-conventions.html),
`units` must be a valid unit string, `standard_name` comes from a fixed list,
and `positive` says whether a vertical axis points `up` or `down`. When
`positive` and the name disagree, the reader is told to warn the user and
follow `positive`.

CF covers only the vertical direction. It has no field for the sign of a force
or moment, so the fields below are ours:

```yaml
fields:
  - name: pitch_moment
    type: number
    unit: kN*m                  # must parse as a unit
    quantity: moment_about_y    # from a list kept in the repo
    positive: bow_down          # from a list; never free text
    frame: vessel_fixed         # from a list
    reference_point: "midship, keel"
    basis: run header           # where this was read
    confirmed_by: <role + date>
```

A numeric column with no `unit`, `positive` or `frame` fails ingestion. Write
`not_applicable` where a field has no meaning, so that a blank always means
"nobody checked". A declared field wins over a name that suggests otherwise,
and the conflict is reported.

### Excel-as-data hazards

First decide whether the workbook is data, a calculation or a canvas (GP-39).
For data, deal with these before trusting any cell (GP-59):

| Hazard | What goes wrong | What to do |
|---|---|---|
| Two date systems | Dates counted from 1904 differ from those counted from 1900 by 1,462 days ([Microsoft](https://support.microsoft.com/en-us/office/date-systems-in-excel-e7fe7167-48a9-4b96-bb53-5612a800b487)) | Read the workbook's date setting, store it, convert to ISO dates |
| False leap day | Excel treats 1900 as a leap year, so serial numbers before 1 March 1900 are one day off ([Microsoft](https://learn.microsoft.com/en-us/troubleshoot/microsoft-365-apps/excel/wrongly-assumes-1900-is-leap-year)) | Flag any date before 1 March 1900 |
| Automatic conversion | Names that look like dates become dates. This affected gene names in 30.9% of 11,117 papers with such lists ([2021 study](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1008984)). Line tags and drawing numbers are open to the same fault | Read identifiers as text. Look for dates inside identifier columns |
| Leading zeros | `00123` becomes `123` | Compare the length with other identifiers in the column |
| Long numbers | Excel keeps 15 digits ([Microsoft](https://support.microsoft.com/en-us/office/excel-specifications-and-limits-1672b34d-7043-467e-8e27-269d656771c3)) | Any number with more than 15 digits is suspect. Go back to the source system |
| Merged cells | Only the top-left cell holds the value; openpyxl gives `None` for the rest ([documentation](https://openpyxl.readthedocs.io/en/stable/api/openpyxl.cell.cell.html)) | Fill from the merged range and record that you did |
| Two layouts for one report | One tool exports both a block layout and a flat table (failure E5) | Detect the layout from the header. One parser for each |

If the damage happened before the file reached you, the original text is gone.
Mark the column `suspect` and ask for the source export.

### Large files: sample to guess, stream to check

Guess the dialect from the start of the file. Check **every** row, one at a
time (GP-60). Default samples are small: 20,480 rows in DuckDB
([documentation](https://duckdb.org/docs/2.0/data/csv/auto_detection.html)) and
100 rows in polars
([documentation](https://docs.pola.rs/api/python/stable/reference/api/polars.scan_csv.html)).
A fault after the sample goes unseen.

Our own probe shows the cost of loading the whole file. On a 22 MB file of
500,000 rows, the first version needed 277 MB of memory. Reading row by row
needs 4 MB and gives the same result, including the one bad row at row 480,002
(counting the header).

### ACE wave-2 CSV/delimited contract

For [#53](https://github.com/vamseeachanta/raw-to-knowledge-playbook/issues/53),
`skills/format-coverage-ledger/resources/csv_dialect_probe.py` is the
repo-local probe for synthetic CSV and delimited fixtures. A usable row records
delimiter, field counts, ragged-row evidence, numeric-column hints, a content
digest, and a convention sidecar for units, sign conventions, coordinate frames,
and producer quirks. The probe also records the encoding and how it was decided;
`assumed` means a person must confirm it. `csv_table`, `delimited_table`, and `ragged_delimited` are
classifier values; they are separate from route targets.

Ragged or unknown-convention rows are hard exclusions in #53, not failed
successes. `% ingested success` remains
`successful_routed_items / eligible_candidate_items * 100`, with hard
exclusions reported separately. #53 classifier records intentionally avoid
durable target paths, retrieval metadata, lifecycle fields, private sidecars,
and persistent metrics; those belong to the implemented #61 durable-output
workflow after exact artifact validation.

The bare-point case is the sharpest version of this. Geometry-point
exports — critical-point lists, reference-curve vertices, and similar `.txt`
dumps from a stability package — arrive as clean three-column `x y z` lists
with **no header, no units, no datum, and no sign convention in-band.** They
parse perfectly and mean nothing on their own. **Never promote bare point
data without a convention sidecar** resolved from the run header, the
incline report, or the source drawing; mark the derivative `partial` until
that resolution is confirmed, never assumed.

### Effort estimation by density

Dataset volume scales effort non-linearly: one standard with 166 tables +
95 figures cost ~10× a sibling with 2 figures. **Estimate
table/figure/column density before committing** to digitize a delimited or
tabular corpus; density, not document count, predicts the work.

## 1.5 Small JSON and config metadata

Small JSON/config files are structured, but structure alone does not make them
knowledge. Wave-1 ingestion classifies JSON by content and schema signals before
route selection:

- Hand-authored configuration with stable keys and readable notes routes
  `metadata_only` unless it is separately cleared for public publication.
- Generated or repetitive JSON routes `excluded_no_ingest` when it shows
  generated timestamps, repeated object templates, high-cardinality cache-like
  lists, package/lockfile signatures, or minified bulk arrays.
- The `.json` extension never decides the route. A config file may be useful
  metadata; a generated cache may be pure noise.
- Kept config rows still carry `extraction_estimate` and `extraction_yield` so a
  shallow or empty parse is visible. Generated/noise exclusions are reported as
  exclusions, not extraction failures.

For code-adjacent sources, never recursively ingest source trees. Extract only
durable documentation signals such as module docstrings, comments, schemas, or
small config records after exclusion and visibility gates pass.

---

## 2. Analysis-model input files (solver decks)

Solver input files (keyword/card-based ASCII, vendor YAML/dat formats) are
the **model definition** — mesh references, material properties, load
cases, analysis options. They are D2 logic in disguise: every value encodes
an engineering decision.

### The canonical practice: parse to config, regenerate the deck

Don't treat the deck as the editable artifact. Parse it into an
**externalized, reviewable config file (YAML)** that holds the engineering
parameters — material constants, safety classes, thresholds, sweep axes,
data locations — and *regenerate* solver inputs from that config.

Why (directive born from building industry deliverables): a hardcoded or
hand-edited deck serves one project; a config-driven generator serves an
industry. The config is git-trackable, diff-reviewable, and a third party
can re-target it by editing YAML with zero code changes. The deck becomes a
build artifact.

### The output-driven contract (a/b/c)

A mature ingestion of a solver domain isn't a file parser — it's a pipeline
defined by the *outcome*:

- **(a) Q&A + assumption ledger** — detect which inputs are missing for the
  requested outcome; ask; where unanswered, supply engineering defaults
  **that are provenance-tagged and surfaced, never silent**. (A parser that
  silently injected defaults had to have them removed; defaults are fine
  when recorded, forbidden when invisible.)
- **(b) prepare solver input** — assemble the deck from config + ledger.
- **(c) sanity-checked output** — results gated by physical-range and
  coverage checks before anyone consumes them.

The assumption ledger is the lane's equivalent of `provisional-unverified`:
it makes the trust state explicit.

### License-independence of extraction

Importing a solver's API or parsing its files proves nothing about license
availability at run time. Design the *extraction* path (parse decks,
read outputs) to work without the solver installed; only the *run* path
(pillar b→c execution) needs the license. This keeps ingestion runnable on
any machine and in CI.

### Round trip: compare values, not text (checked 2026-12)

This block and the next two answer
[issue #9](https://github.com/vamseeachanta/raw-to-knowledge-playbook/issues/9).

**Deck → config → deck must give the same parsed model, not the same file.**
A correct writer still changes the text. pyNastran's own round-trip test notes
that the new deck differs in card order, field precision and fields left out
because they held the default
([documentation](https://pynastran-git.readthedocs.io/en/v0.8/quick_start/test_bdf.html)).
OrcaFlex drops comments when it saves a text file
([documentation](https://www.orcina.com/webhelp/OrcaFlex/Content/html/Textdatafiles.htm)).

1. Parse deck A to config A. Write deck B from config A. Parse deck B to
   config B.
2. Config A and config B must be equal, value by value, at full precision.
3. Keep a short list of allowed text differences: order, spacing, comments,
   number format. Anything else fails.
4. Count what the parser did not understand. An unread card or keyword fails
   the test even if everything else matches.
5. Save comments separately. Engineers record reasons there.

### The assumption ledger

No standard was found that records who supplied a default value and why. The
nearest is FMI, which marks whether a start value is exact, approximate or
calculated ([FMI 3.0.2](https://fmi-standard.org/docs/3.0.2/)). Use its idea
and keep our own fields:

```yaml
- parameter: seabed_friction
  value: 0.5
  unit: "-"
  origin: assumed      # given | solver_default | assumed | calculated
  source: <document and clause, solver version, or the person's role>
  reason: <one line>
  affects: [<results that depend on it>]
  confirmed_by: null   # stays open until a person confirms
```

Solver defaults belong in the ledger too. OrcaFlex fills in any value a text
file leaves out (same page as above), so a short file can hide many choices.

### Version and unit hazards

| Hazard | What goes wrong | What to record |
|---|---|---|
| No unit system in the solver | LS-DYNA cannot be told its units ([Ansys](https://lsdyna.ansys.com/units-d33)). A mixed set runs without a warning | The full set: length, mass, time, force, stress. Check steel density and gravity in that set |
| Mass entered as weight | Nastran-family solvers scale mass with `WTMASS`, default 1.0 ([Altair](https://help.altair.com/hwsolvers/os/topics/solvers/os/param_wtmass_bulk_r.htm)). One solver also uses it to convert gravity loads, by option ([Autodesk](https://help.autodesk.com/cloudhelp/2022/ENU/NSTRN-Reference/files/GUID-CD993D17-83C2-45C5-A91B-0AE4543C132C.htm)) | `WTMASS`, the gravity option, and total mass from the solver's own report |
| Text file read by another version | OrcaFlex warns that a text file may fail to load, or load with another meaning, in a different version ([documentation](https://www.orcina.com/webhelp/OrcaFlex/Content/html/Datafiles.htm)) | Solver name and exact version with every deck |
| Inactive data missing | The same page says a text file holds active data only | Whether the config came from the binary or the text file |
| Metadata ignored by a reader | Capytaine reads WAMIT mesh files but ignores their other data, such as gravity ([documentation](https://capytaine.org/stable/user_manual/mesh.html)) | Every field the reader skipped |

**Comparing two models.** Compare the parsed configs, field by field, and group
the changes: geometry, material, loads, options. pyNastran has a deck
comparison, but it leaves out constraints and list data
([documentation](https://pynastran-git.readthedocs.io/en/latest/reference/bdf/mesh_utils/pyNastran.bdf.mesh_utils.bdf_diff.html)),
so it cannot be the only review gate. No general open tool was found.

---

## 3. Solver output listings and exports

Solver results arrive as text listings or spreadsheet exports with
**block-marked structure**: repeated text header rows delimit blocks
(e.g., a matrix block per frequency, with mid-column regime changes), DOF
row labels, magnitude/phase column pairs.

Hard-won rules:

- **Expect at least two coexisting formats per solver** — the native GUI
  export (complex, multi-sheet, text-marked blocks) and a
  pipeline-processed format (clean columns). One parser per format,
  **auto-detected by header inspection**, never by filename. Prefer the
  pipeline format for anything new; keep the native parser for legacy.
- **Block-marked text is not a table.** Parsing a frequency-block listing
  as flat tabular data interleaves block headers with values — the same
  class of defect as PDF contaminated merges (failure A8), arriving through
  a "clean" channel.
- **Extension ≠ dimension — classify by first lines, not by suffix.** A
  solver input deck (D2 logic) and an output listing (D1 results) routinely
  *share* an extension. One folder of a stability package held two `.TXT`
  files: one a tank-summary **output** listing with real result tables
  (capacities, weights, LCG/VCG/FSM), the other a **run script** — a
  report-definition that *generates* hydrostatics, whose computed numbers
  live in a binary print file and a PDF, not in the `.TXT` at all. Same
  extension, opposite dimension, opposite value. Before routing any solver
  text file as "results," read its first lines and classify it — a results
  header banner versus run commands — and route on that, never on the
  extension.
- Output values feed pillar (c) sanity checks before they feed anything
  else.

### Parser design: the tests matter more than the method (checked 2026-12)

This block and the three after it answer
[issue #10](https://github.com/vamseeachanta/raw-to-knowledge-playbook/issues/10).

No independent comparison was found of grammar, regular-expression and template
parsers on engineering listings. So use the simplest method that fits:

| Listing | Method |
|---|---|
| Fixed blocks with clear headers | A small state machine: find the header, read the block, check the row count |
| Many similar layouts | One template per layout |
| Nested or recursive text, such as OpenFOAM dictionaries | A grammar, or an existing parser |

Copy the test discipline of [cclib](https://cclib.github.io/development.html),
which reads the output of many chemistry programs:

- Keep sample files for each program **version**, not only each program.
- Add a regression test for every parser bug, with the file that broke it.
- Call a value *supported* only if a test checks it, and build the support
  table from the tests.

### Results store

| Layer | Form | Holds |
|---|---|---|
| Raw | Original file in the private archive | The only proof of what the solver printed |
| Run record | One row per run | Run ID, solver and version, deck token, assumption-ledger ID, start time, exit status, warnings count |
| Values, long form | `run_id, case, item, location, component, frequency, value, unit, printed_text` | Every parsed number, with its text as printed |
| Fields and large arrays | NetCDF or HDF5 with units on each variable | Grids, time series, mode shapes |

Store `printed_text` so that a rounding question can be settled later. Complex
numbers need care: NetCDF has no complex type, and Capytaine writes separate
real and imaginary parts
([documentation](https://capytaine.org/stable/user_manual/export_output.html)).
Where the stored results go is a separate choice, covered by
[issue #12](https://github.com/vamseeachanta/raw-to-knowledge-playbook/issues/12).

### Sanity gates: a starting set

*Derived* means the gate follows from mechanics and needs no citation.
*Published* means the linked source gives it. Limits marked **set** must be
chosen for each project and written down before the run is read.

| Discipline | Gate | Limit | Basis |
|---|---|---|---|
| Any | Every requested case, location and component is present; no blanks, NaN or overflow marks | All | Derived |
| Any | Solver finished normally; warnings counted and read | All | Derived |
| Static structural | Sum of reactions equals the sum of applied loads, for each direction and moment | **set** | Derived |
| Static structural | Total mass and centre of gravity match the model register | **set** | Derived |
| Explicit dynamics | Hourglass energy of each part against its peak internal energy | Under 10%, a rule of thumb | [Published](https://lsdyna.ansys.com/?p=3243) |
| Modal | Number of near-zero modes equals the free rigid-body modes | Exact | Derived |
| Wave diffraction | Added-mass and damping matrices are symmetric at zero speed | **set** | Derived |
| Wave diffraction | Diagonal damping is not negative | **set** | Derived |
| Wave diffraction | Damping goes to zero at very high frequency, and in deep water also at very low frequency. **Exception:** for a surface body in finite depth, heave damping, and roll and pitch damping coupled to it, tend to a non-zero value at low frequency | **set** | Published: [Aqwa](https://ansyshelp.ansys.com/public/Views/Secured/corp/v261/en/aqwa_thy/aqwathy_TDDS_radiation.html), and [WAMIT section 3.9](https://wamit.com/manualv7.4/wamit_v74manualch3.html) for the exception |
| Wave diffraction | Wave force from the Haskind relation agrees with direct pressure integration | **set** | [WAMIT offers both](https://wamit.com/manualv7.4/wamit_v74manualch3.html); no limit given |
| Vessel motion | In very long waves a free-floating body follows the surface: heave amplitude divided by wave amplitude tends to 1 | **set** | Derived |

ASME V&V 10 and V&V 20 set out how to validate a model. They are not a list of
limits, so do not cite them for one. A failed gate stops publication. It does
not say which side is wrong.

### Comparing two exports of one run

Set the tolerance from the digits printed, not from a library default. The
defaults differ: `numpy.isclose` uses a relative 1e-5 and `pytest.approx` 1e-6
([numpy](https://numpy.org/doc/stable/reference/generated/numpy.isclose.html),
[pytest](https://docs.pytest.org/en/stable/reference/reference.html#pytest-approx)).
Two printed values agree when both could be roundings of one number:

```python
from decimal import Decimal


def half_unit(text):
    """Largest rounding error in a printed number: half of its last digit."""
    return Decimal(5).scaleb(Decimal(text).as_tuple().exponent - 1)


def same_result(a, b):
    """True when two printed values can be roundings of one number."""
    return abs(Decimal(a) - Decimal(b)) <= half_unit(a) + half_unit(b)
```

`1.234E+03` and `1234.4` agree; `1.234E+03` and `1234.6` do not. Convert units
before comparing, and scale the rounding error with them. If a difference is
larger than rounding, look for another cause. Do not widen the tolerance.

### Conventions at the results boundary

Two solvers can agree and still print different numbers. Capytaine returns wave
force phase as a lag and WAMIT as a lead, so their complex forces are conjugates
of each other ([Capytaine](https://capytaine.org/stable/user_manual/conventions.html)).
WAMIT output is also scaled by a length that must be known to recover the units.
Extend the GP-34 sidecar for every results file:

- Time factor: `exp(-iωt)` or `exp(+iωt)`, and phase as lead or lag
- Phase reference point, and wave direction as *coming from* or *going to*
- Axes, origin and rotation order; degrees or radians
- Scaling: none, or the length, density and gravity used
- Amplitude, double amplitude, or significant value

A missing entry blocks any combination with results from another solver.

---

## What "verified" means in this lane

| Lane | Verifier |
|---|---|
| CSV / delimited | Field-count + content-hash validation; convention sidecar reviewed |
| Solver input deck | Round-trip: config → generated deck → re-parsed config is identical in values, with nothing unread; assumption ledger reviewed |
| Solver output | Physical/range/coverage sanity gates; cross-format parity within printed rounding (native vs pipeline export of the same run); conventions recorded |

Same trust model as every other lane: **nothing is trusted because it
parsed.** Structure is a hypothesis the verifier must confirm.
