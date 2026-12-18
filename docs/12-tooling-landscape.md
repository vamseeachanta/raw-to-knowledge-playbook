# Vetted Tooling Landscape (researched & license-verified, 2026-06)

Open-source tools worth integrating, per lane. Every entry was checked
against its repo for **license**, **maintenance signal** (recent releases /
commit activity), and **fidelity evidence** (benchmarks where they exist).
Verdicts use the trust rubric below. Re-verify before adoption — this
landscape moves fast (snapshot: June 2026).

## Trust rubric

A tool earns **ADOPT** only if it clears all four gates:

| Gate | Test |
|---|---|
| **License** | Permissive (MIT/BSD/Apache-2.0) for anything that might ship; GPL/AGPL tools only process-isolated or internal-only, recorded in a license register |
| **Maintenance** | Release or meaningful commits within ~6 months; not a one-person abandonware risk for a core dependency |
| **Evidence** | Independent benchmark or production reputation, not just a README claim |
| **Integration cost** | Fits as a *component* in our pipeline — we adopt libraries and patterns, never migrate to someone else's framework runtime |

**EVALUATE** = promising, needs a bounded pilot before adoption.
**AVOID** = license, staleness, or lock-in disqualifies it.

---

## Lane 1 — PDF text & layout (docs 01–02)

| Tool | License | Verdict | Why |
|---|---|---|---|
| **Docling** (IBM / Linux Foundation) | MIT (code), Apache-2.0 (VLM), CDLA-Permissive-2.0 (table model weights) | **ADOPT (re-confirmed 2026-12)** | Structured `DoclingDocument` output; permissive code; ahead of `find_tables()` on all four datasets of the one independent benchmark that ran both ([benchmark block](#born-digital-pdf-extractor-benchmark-2026-12)). An earlier version of this row quoted "97.9% cell accuracy": that was one table of 48 entries in a vendor-comparison blog, so it has been removed |
| **pdfplumber** | MIT | **ADOPT** | License-clean text + geometry; the natural permissive fallback to PyMuPDF |
| **pypdf** | BSD-3 | **ADOPT** | PDF operations (split/merge); not an extractor |
| **PyMuPDF** | ⚠️ **AGPL-3.0** | **KEEP, FLAGGED** | Fastest extractor (~8–12× pdfplumber) — fine for an internal, non-distributed pipeline, but AGPL obligations trigger on distribution or network service. Record in the license register; keep pdfplumber/Docling as the exit path |
| **MinerU** | ⚠️ Apache-2.0 plus extra terms; weights licensed separately | EVALUATE (re-confirmed 2026-12) | Strong all-rounder, esp. mixed/scanned. The extra terms require a commercial license above 100 million monthly users or USD 20 million monthly revenue (affiliates included), and a visible notice in any online service built on it. Check each weight set: some are tagged AGPL-3.0, others Apache-2.0 |
| **unstructured** (OSS) | Apache-2.0 | EVALUATE | Great typed-element model (`Title/Table/NarrativeText` + page/coords) for normalization; weak on complex tables; heavy dependency tree — vendor selectively |
| **markitdown** (Microsoft) | MIT | EVALUATE | One-call Office/PDF→Markdown convenience; lossy on complex tables — first-pass only |
| **Apache Tika** | Apache-2.0 | EVALUATE | Format detection + text fallback across 1000+ types; JVM service |
| **marker** | ⛔ GPL + revenue-gated weights | AVOID | License double-bind for integration |
| **MegaParse** | Apache-2.0, stale (no release ~15 mo) | AVOID | Superseded by Docling/MinerU |

**Rasterizer prerequisite (image/vision PDF lanes).** The table above vets
PDF *extractors* but is light on the **rasterizer** that image/vision read
paths silently depend on. Many "PDF→image" and VLM read paths shell out to
**`pdftoppm` (Poppler)** to render pages, and many convenience wrappers do
the same under the hood. Treat the rasterizer as a **HARD PREREQUISITE** for
any image/vision PDF lane — Poppler (`pdftoppm`) or an equivalent must be on
`PATH`. Field observation: on a box where Poppler was absent, every PDF was
*reached* instantly (path resolved, bytes readable) and then failed at
render — `pdftoppm failed: Command 'pdftoppm' not found or is in an unsafe
location`. The whole corpus looked "unavailable," but storage was fine: a
missing local binary, not connectivity. This is its own failure class —
**reachable ≠ parseable**: a source can be located and opened yet remain
unrenderable because a downstream binary is missing, distinct from
not-found / permission / timeout (good-practice treatment in doc 05).
License note: Poppler is **GPL-2/3** — process-isolated CLI use is fine;
record it in the license register alongside the PyMuPDF/AGPL flag.

## Lane 2 — Table extraction (docs 02–03)

| Tool | License | Verdict | Why |
|---|---|---|---|
| **gmft** | MIT | **EVALUATE** (was ADOPT, pilot first) | Wraps Microsoft Table-Transformer; CPU-only, light deps; CSV-native. No benchmark figure is published for it, and its author lists merged cells as a known failure. Second arm of the pilot, not the first |
| **Camelot v2** | MIT | **ADOPT (pilot first), re-confirmed 2026-12** | Deterministic "lattice" extraction for *ruled* tables — the case that matches engineering-code tables; new ML flavor for borderless |
| **table-transformer** (Microsoft) | MIT, **repository archived** (last push 2024-06) | Use only through gmft or Camelot | Structure model under both tools. No upstream fixes |
| **tabula-py** | MIT, slowing | AVOID | Camelot covers it, fresher |

### Born-digital PDF extractor benchmark (2026-12)

This block answers [issue #2](https://github.com/vamseeachanta/raw-to-knowledge-playbook/issues/2):
do newer extractors beat PyMuPDF `find_tables()` on engineering-standards tables?

**Answer: probably, but nobody has measured it on standards.** Docling beat
`find_tables()` on all four datasets of the only independent benchmark found
that ran both. The smallest gap was on the dataset closest to our sources:
bordered tables typeset in Word. No published test covers multi-row headers,
units rows or merged cells in engineering standards, so the
[pilot](case-studies/born-digital-pdf-extractor-pilot.md) has to measure that.

| Tool | License | Latest release (checked 2026-12-18) | Independent result: TEDS F1, detection plus structure [8] | Other published result (different test, do not compare across rows) | Verdict change |
|---|---|---|---|---|---|
| **PyMuPDF `find_tables()`** (baseline) | AGPL-3.0 | 2.3, 2026-12-18 | Table-BRGM **0.62**; PubTables 0.27; Table-arXiv 0.17; ICDAR-2013 0.49 | None for the newer `refine` option, which is off by default [9] | None: KEEP, FLAGGED |
| **Docling** | MIT | 2.159.1, 2026-12-16 | Table-BRGM **0.79**; PubTables 0.86; Table-arXiv 0.69; ICDAR-2013 0.90 | TEDS 96.75 on PubTabNet, run by the authors on cropped table images [10] | None: ADOPT, with the false figure removed |
| **Camelot** (lattice) | MIT | 2.2.0, 2026-11-21 | Table-BRGM **0.68**; PubTables 0.20; Table-arXiv 0.13; ICDAR-2013 0.50 (tool version not stated) | ML flavor in v2: TEDS about 0.37 on borderless FinTabNet tables, against about 0.20 for its other borderless flavors; maintainers' figures [11] | None: pilot first |
| **MinerU** | Apache-2.0 plus extra terms | 4.4.6, 2026-12-13 | Not tested | MinerU2.5 vision model: table TEDS 88.22 on OmniDocBench, run by the authors [12]. The older pipeline mode scores lower | None: EVALUATE |
| **gmft** | MIT | 0.4.4, 2026-07-24 | Not tested | None published. The original Table-Transformer model scored GriTS 0.975 for structure on complex tables in its own test set, with every cell right in 69% of them (authors' figures) [13]. gmft uses its model family; later weights were not measured there | Down: ADOPT to EVALUATE |

How to read the table:

- **TEDS and GriTS are similarity scores, not cell accuracy.** The last row
  shows why this matters: at GriTS 0.975, about three complex tables in ten
  still contain at least one wrong cell. Vision verification stays.
- **Table-BRGM** is a set of geological reports written in Word. The benchmark
  authors note that rule-based tools do well there because the tables have
  borders.
- The benchmark counts missed and false table detections, so its scores are
  lower than scores measured on cropped tables.

**Reading order (RQ2).** On papers and README files block order is an easy
problem: a simple heuristic scored above 96 on a rank-correlation measure [14].
In OmniDocBench, seven of the eight systems tested made their worst reading
order errors on complex layouts; plain two-column pages were not always harder
than single-column ones [2].
Neither tests two-column normative text, and no study was found that links
layout-aware extraction to better clause citations.

**Equations (RQ4).** Text-layer tools give Unicode characters, not LaTeX. Open
vision models do better; the [pilot page](case-studies/born-digital-pdf-extractor-pilot.md)
explains why an equation lane is deferred.

## Lane 3 — OCR & scans (doc 11)

| Tool | License | Verdict | Why |
|---|---|---|---|
| **PaddleOCR / PP-StructureV3** | Apache-2.0 | **ADOPT** | Permissive table and layout structure with built-in orientation correction; OmniDocBench v1.5 overall 86.73, table TEDS 81.68 ([PaddleOCR authors](https://arxiv.org/abs/2510.14528)). An earlier version of this row quoted 96.3%, which belongs to a different model, PaddleOCR-VL-1.6. Only friction is the PaddlePaddle dependency |
| **Tesseract** | Apache-2.0 | **ADOPT (baseline)** | Mature CPU fallback for clean printed text |
| **docTR** | Apache-2.0 | EVALUATE | Fully-permissive modular alternative if the Paddle dep is unwanted; confidence scores better calibrated than PaddleOCR's on receipts ([arXiv 2409.04117](https://arxiv.org/abs/2409.04117)) |
| **olmOCR** (AllenAI) | Apache-2.0 | EVALUATE | Strong VLM OCR (equations, hard scans); needs ≥12 GB GPU (not re-checked). Last release 2026-03, so it now misses the six-month maintenance gate |
| **OpenCV** preprocessing | Apache-2.0 | **ADOPT** | Deskew/denoise + **Laplacian-variance blur score** — a cheap signal for sorting scans. No validated cut-off is published: set it on your own scans ([doc 11](11-imagery-and-scans.md#what-the-evidence-supports-checked-2026-12)) |
| **surya** | ⚠️ weights free <$5M revenue | EVALUATE | Excellent, but revenue-thresholded weights — check applicability |
| **unpaper** | ⛔ GPL-2.0 | CLI-only if at all | OpenCV covers the need permissively |
| **Nougat** (Meta) | ⛔ NC weights, abandoned | AVOID | Superseded |
| **LayoutParser** | Apache-2.0, discontinued | AVOID | Use Docling/Paddle layout instead |

## Lane 4 — Excel logic & Office (doc 09)

| Tool | License | Verdict | Why |
|---|---|---|---|
| **openpyxl** | MIT | **ADOPT** | Reads formula strings + cell graph; the universal base (slow cadence, stable) |
| **python-calamine** | MIT (Rust core) | **ADOPT** | Fastest bulk *data* reads (pandas `engine="calamine"`) |
| **formulas** | ⚠️ EUPL-1.1 (reciprocal, incl. SaaS) | EVALUATE, arm's length | Widest stated coverage of the Python evaluators + dependency DAG; use as a *library/CLI oracle* generating expected outputs for hand-ported code — don't redistribute derivatives; counsel check before bundling |
| **LibreOffice** (headless) | MPL-2.0 | **ADOPT as separate process** | Full spreadsheet program, so the natural second oracle; set *Recalculation on File Load* to *Always* or it may return old cached values |
| **Formualizer**, **IronCalc** | Apache-2.0 / MIT | EVALUATE | New permissive engines, released 2026-12 and 2026-10. Both pre-1.0 with no independent accuracy test. See the table below |
| **xlcalculator** | MIT | AVOID for new work | No release since 2023-02; no array formulas |
| **pycel / koala2** | ⛔ GPL-3.0 | AVOID in product | Internal one-off migration use only. pycel is still developed but last released in 2021 |
| **oletools / olevba** | BSD-2 (core) | **ADOPT, caveat** | VBA macro source extraction; ⚠️ its `pcodedmp` dependency is GPLv3 and **installs by default**, so run it as a separate process and do not bundle it |
| **python-docx / python-pptx** | MIT | **ADOPT** | De-facto structured Word/PPT access (headings, tables, shapes, styles) |
| **mammoth** | BSD-2 | **ADOPT** | docx → *semantic* Markdown via styles — exactly the D3 report-template extraction |

**Key finding (changed 2026-12):** permissive, maintained evaluators now exist,
but **none has an independent accuracy test against Excel**. The working
pattern stays: `openpyxl` reads the formula graph → `formulas` or LibreOffice
(separate process) recalculates as the *test oracle* → the ported Python is
hand/agent-written and verified against the oracle on `cached_ok` cells
(GP-28). Pilot Formualizer and IronCalc by running them on workbooks whose
cached values are known good.

### Excel formula evaluators (2026-12)

Checked 2026-12-18. Function counts are the authors' own, except IronCalc's,
which is our count of its documentation pages. They say how many functions
exist, not how many match Excel.

| Engine | License | Latest release | Stated functions | Circular references | Dynamic arrays |
|---|---|---|---|---|---|
| formulas (Python) | EUPL-1.1 | 1.3.4, 2026-03 | 483 of 536 | Yes, optional | Not stated |
| LibreOffice Calc | MPL-2.0 | Not checked | Not stated | Yes, optional | Not checked |
| Formualizer (Rust, Python) | Apache-2.0 / MIT | 0.18.0, 2026-12 | 400+ | Yes | README says yes; its test notes, which may be older, list them as skipped |
| IronCalc (Rust) | Apache-2.0 / MIT | 0.9.1, 2026-10 | About 460 documented | No: reports an error | Not checked |
| Apache POI (Java) | Apache-2.0 | 6.0.1 | 280 can be evaluated | Not checked | Not checked |
| HyperFormula (JavaScript) | ⛔ **Proprietary from 4.0.0** (2026-12-02); GPL-3.0 before | 4.0.0, 2026-12 | 433 of 515 | No: reports an error | Partial |
| xlcalculator (Python) | MIT | 0.5.0, 2023-02 | Not stated | Not checked | No |
| pycel (Python) | GPL-3.0 | 1.0b30, 2021-10 | Not stated | Yes, optional | Not stated |

Formualizer is mostly one person's work, so it fails the rubric's
one-person-risk test for a core dependency. That matters less for a test tool
that is easy to replace.

## Lane 5 — CSV / delimited / validation (doc 10)

| Tool | License | Verdict | Why |
|---|---|---|---|
| **CleverCSV** | MIT | **ADOPT** (0.8.5, 2026-05) | Research-grade dialect detection: 97% over two sets of real files, 93.8% on the harder one; 21% better than stdlib `Sniffer` on *messy* files only (authors' figures) — the front door for every delimited file (GP-32 automated). Does not find preambles or multi-row headers |
| **frictionless-py** | MIT | **ADOPT** (5.21.0, 2026-10) | Table Schema + Data Package **metadata sidecars**. Has no field for unit, sign or frame, so add ours ([doc 10](10-structured-data-and-model-files.md#the-sidecar-standard-frictionless-by-default)) |
| **pandera** | MIT | **ADOPT** | Lightweight in-pipeline dataframe schema asserts |
| **csvkit** | MIT | ADOPT (CLI tier) | Shell-level inspection/wrangling |
| **Great Expectations** | Apache-2.0 | EVALUATE | Heavyweight; only if a governed expectation catalog is needed |
| **visions** | ⚠️ BSD-4 (advertising clause) | EVALUATE | Type inference; minor compliance friction |
| **Pint** | BSD-3 | **ADOPT for unit checks** (0.26.2, 2026-10) | Parses and converts unit strings. Records no sign or frame, and no accuracy figure exists for messy column names |
| **DuckDB** | MIT | EVALUATE | Fast CSV and Parquet queries. On the [Pollock](https://github.com/HPI-Information-Systems/Pollock) test, version 1.2 in automatic mode scored 9.08 against 9.19 for CleverCSV 0.7.4 (simple score), and 8.44 against 9.45 when weighted by how common each fault is. Samples 20,480 rows by default |
| **openpyxl** (as data reader) | MIT | **ADOPT** | Exposes the date system and merged ranges needed by GP-59. Last release 2024-06 |
| **CSVW tools** | Mixed | AVOID as default | W3C repository archived. The Python `csvw` package (Apache-2.0) is still updated if a consumer needs the format |

Sources checked 2026-12: [Table Schema](https://datapackage.org/standard/table-schema/),
[CSVW model](https://www.w3.org/TR/tabular-data-model/),
[CF Conventions 1.11](https://cfconventions.org/Data/cf-conventions/cf-conventions-1.11/cf-conventions.html)
(1.13 is the latest release), and the gene-name studies of
[2016](https://genomebiology.biomedcentral.com/articles/10.1186/s13059-016-1044-7) and
[2021](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1008984).

## Lane 6 — Imagery & photo evidence (doc 11)

| Tool | License | Verdict | Why |
|---|---|---|---|
| **ImageHash** | BSD-2 | **ADOPT** | Perceptual hashing to find copies of one frame. Publishes no distance limit; calibrate it, and never use it to thin a dated series ([doc 11](11-imagery-and-scans.md#file-integrity-and-duplicates)) |
| **Pillow / ExifRead** | MIT-CMU / BSD-3 | **ADOPT** | In-process EXIF capture metadata |
| **ExifTool** | ⚠️ GPL or Artistic | ADOPT as separate process | Gold standard for full IPTC/XMP/GPS; process isolation keeps our code clear |
| **Qwen-VL family** (open VLM) | Apache-2.0 | **ADOPT (self-host track)** | Strongest open VLM for on-prem photo description of confidential archives |
| Hosted vision (Claude/GPT) | proprietary API | ADOPT (default track) | Highest quality where data sensitivity permits; all VLM output enters the provisional→verified gate as a *claim* |
| **Florence-2** | MIT | EVALUATE | Cheap captioning/region tasks, not rich description |
| **PaliGemma 2** | ⚠️ Gemma license (non-OSI) | EVALUATE | Review use restrictions first |

## Lane 7 — Chunking, retrieval & evaluation patterns (docs 14–15)

Expanded with license-screened verdicts and primary-source evidence in
[doc 14 (chunking & embedding)](14-chunking-and-embedding.md) and
[doc 15 (retrieval evaluation)](15-retrieval-evaluation.md). Patterns to
**borrow** (not frameworks to migrate to):

| Component / pattern | Source | License | Why |
|---|---|---|---|
| **HybridChunker + contextualize()** | Docling | MIT | Structure-aware chunking that never slices tables/headings; metadata-enriched chunk text |
| **Contextual Retrieval** | Anthropic (technique) | n/a | Prepend 50–100-token context per chunk before embedding; ~35–67% retrieval-failure reduction reported |
| **Ingestion dedup via content-hash docstore** | LlamaIndex `IngestionPipeline` | MIT | Borrow the pattern: hash → skip re-ingest |
| **Human-in-the-loop chunk review** | RAGFlow | Apache-2.0 | Visual accept/correct before promotion — mirrors our provisional→verified gate |
| **RAGAS context precision/recall** | RAGAS | Apache-2.0 | Puts a number on "did chunking surface the right material" |
| **Citation ID = doc version + content hash** | RAG-citation writeups | pattern | Provenance bound as structured metadata, not answer text — fabrication-resistant; matches our fail-closed citation contract |
| LangChain loader wrappers | — | — | **AVOID**: indirection + churn; call the underlying libraries directly |
| LlamaParse (SaaS) | — | proprietary | **AVOID** for private archives: data egress + lock-in |

## Lane 8 — CAD geometry, B-rep & 2D drawings (doc 21)

License-verified firsthand against each repo (a rate-limited multi-agent pass had
abstained on the licenses — see the orchestration caveat below). The kernel is
LGPL; most of the usable Python layer is permissive.

| Tool | License | Verdict | Why |
|---|---|---|---|
| **pythonocc-core** (OCCT bindings) | LGPL-3.0 (kernel LGPL-2.1+exc) | **ADOPT, internal** | Most complete STEP/IGES data-exchange + tessellation; **confirmed: OCCT 7.9 writes AP242**. Import-safe for permissive code; keep replaceable |
| **CadQuery / build123d** | Apache-2.0 | **ADOPT** | Pythonic parametric BREP authoring on OCCT (via OCP) — the variant-generation engine |
| **cascadio** | MIT | **ADOPT** | pip STEP→GLB via OCCT, **no compile** — the light viz/derivative path for trimesh |
| **manifold3d** | Apache-2.0 | **ADOPT** | Guaranteed-watertight mesh Boolean (Blender/OpenSCAD's kernel); pushes 3MF + glTF `EXT_mesh_manifold` over lossy STL |
| **ezdxf** | MIT | **ADOPT** | DXF read/write + title-block/entity extraction (DXF only — DWG needs ODA) |
| **trimesh / meshio** | MIT | **ADOPT** | Mesh I/O + glTF/3MF derivatives (trimesh glTF needs `networkx`) |
| **ODA File Converter** | free, **proprietary EULA** | KEEP, FLAGGED | DWG↔DXF (all versions) with no AutoCAD seat; external install, never bundle |
| **FreeCAD 1.0** (`freecadcmd`) | LGPL | EVALUATE | Headless batch convert; InventorLoader addon claims native `.ipt` read — **pilot, unverified** |
| **LibreDWG** | ⛔ **GPL-3.0** | CLI-only | DWG reader ~complete, writer older-versions; copyleft → arms-length subprocess only |
| **Datakit CrossCad/Ware** | commercial SDK | (paid) | The only non-seat native SolidWorks/Inventor reader |
| **CAD-AI: UV-Net, AAGNet, DeepCAD, MFCAD** | **MIT** | EVALUATE | B-rep feature recognition + embeddings + datasets — commercial-OK (UV-Net has no pretrained weights) |
| **CAD-AI: cadrille, CAD-Coder** | Apache-2.0 | EVALUATE | text/image → CadQuery code; commercial-OK |
| **CAD-AI: CAD-Recode, Point2CAD, BRepNet** | ⛔ **CC-BY-NC** | AVOID in product | Strong point-cloud/B-rep models but **non-commercial** — research/prototype only |

**Key finding:** the most valuable native formats (SolidWorks/Inventor/Parasolid)
have **no OSS reader** — extraction is license-free only on neutral formats
(STEP/IGES/Parasolid-via-export); native read is seat-gated. Half the best CAD-AI
models are CC-BY-NC and cannot ship.

> **Orchestration caveat (carries to [doc 06](06-multi-agent-orchestration.md)):** a fan-out deep-research run
> degraded twice — its *synthesis* agent returned a stub, and the *verify* phase
> was API-rate-limited into mass abstentions. The recovery: **hand-synthesize from
> the verifier's per-claim log** (the votes survived even when the summary didn't)
> and **re-verify decision-critical facts (licenses) firsthand**. Never adopt a
> license from a rate-limited verifier's abstain.

## Lane 9 — Solver input and output files (doc 10)

Licenses and releases checked 2026-12-18. "Deck" is an input file.

| Tool | License | Verdict | Why |
|---|---|---|---|
| **pyNastran** | BSD-style (GitHub shows no standard label; read the file) | **ADOPT** | Reads and writes Nastran decks and results in pure Python. Last tagged release is 1.4.1 (2024-03); the main branch is active. Its two documentation pages list 406 and 427 cards |
| **meshio** | MIT | ADOPT for meshes only | Reads and writes mesh content of Abaqus, Nastran and many other formats. Does not carry loads, materials or steps. Last release 2024-01 |
| **ansys-mapdl-reader** | MIT | EVALUATE | Reads archive decks and binary results without a running solver; its README calls it legacy |
| **PyMAPDL** | MIT | Run step only | Talks to a running solver, so it is not a license-free reader |
| **PyDYNA** | MIT | EVALUATE | Creates LS-DYNA keyword files. Reading an existing deck is not stated |
| **lasso-python** | BSD-3 | EVALUATE | LS-DYNA results only |
| **Capytaine** | Apache-2.0 | **ADOPT** | Open wave-diffraction solver. Reads common mesh formats, and documents sign and phase differences from WAMIT and Nemoh |
| **windIO** | Apache-2.0 | STUDY | Good example of a model defined in YAML and checked against a schema |
| **cclib** | BSD-3 | STUDY | Chemistry, not engineering, but the best example of testing a parser across versions |
| **foamlib, fluidfoam** | ⛔ GPL-3.0 | Separate process only | OpenFOAM dictionaries and results |
| **BEMRosetta** | ⛔ GPL-3.0 | Separate process only | Converts and compares wave-diffraction results between many solvers |
| **ccx2paraview** | ⛔ GPL-3.0 | Separate process only | CalculiX results |
| **abapy** | ⛔ GPL-2.0, last release 2016 | AVOID | Stale |
| **TextFSM** | Apache-2.0 | EVALUATE | Template parser for repeated text layouts; made for network equipment |

**Key finding:** no maintained open tool was found that reads a complete Abaqus,
CalculiX or LS-DYNA deck. Plan for a small parser per project for those, with
the round-trip test of
[doc 10](10-structured-data-and-model-files.md#round-trip-compare-values-not-text-checked-2026-12).

---

## License register (flags to carry)

| Dependency | License | Containment |
|---|---|---|
| PyMuPDF | AGPL-3.0 | Internal-only; never distribute/serve; exit path = pdfplumber/Docling |
| Poppler (`pdftoppm`) | GPL-2/3 | Rasterizer prerequisite for image/vision PDF lanes; separate-process CLI invocation only |
| formulas | EUPL-1.1 | Arm's-length oracle use; no derivative redistribution |
| ExifTool | GPL/Artistic | Separate-process invocation only |
| pcodedmp (required by oletools) | GPL-3.0 | Installed with oletools by default; separate-process use only, never bundled |
| surya weights | OpenRail-M (<$5M rev) | Verify threshold before use |
| marker, pycel, koala2, unpaper | GPL family | Not integrated |
| pythonocc-core / OCCT / OCP | LGPL | Import-safe (dynamic); keep replaceable; don't statically vendor |
| LibreDWG | GPL-3.0 | Separate-process CLI only; ODA File Converter is the permissive-by-EULA exit |
| ODA File Converter | proprietary (free) | External install; never bundle/redistribute |
| CAD-Recode / Point2CAD / BRepNet | CC-BY-NC(-SA) | Research/prototype only; excluded from any shipped/client pipeline |
| Datakit CrossCad/Ware | commercial | Paid SDK; only path to native SW/Inventor read without a seat |
| foamlib, fluidfoam, BEMRosetta, ccx2paraview | GPL-3.0 | Separate-process use only; never imported by shipped code |

## Credible written resources (verified)

1. Docling technical report (AAAI 2025) — arxiv.org/abs/2501.17887
2. OmniDocBench (CVPR 2025) document-parsing benchmark — github.com/opendatalab/OmniDocBench
3. CleverCSV dialect-detection paper — van den Burg et al., *Data Mining and Knowledge Discovery* 33 (2019)
4. EuSpRIG spreadsheet-risk research & horror stories — eusprig.org (the evidence base for GP-28/30). Error rates depend on how hard the audit looked: 94% of 85 spreadsheets inspected closely ([Panko 2015](https://arxiv.org/abs/1602.02601)), 24% of 367 in lighter field audits ([Panko 2000](https://arxiv.org/abs/0802.3457)). The "~88%" quoted here before was not found in the sources read
5. Frictionless Data specifications (Table Schema / Data Package) — specs.frictionlessdata.io
6. Anthropic Contextual Retrieval — anthropic.com/news/contextual-retrieval
7. RAGAS retrieval-quality metrics — github.com/explodinggraphs/ragas
8. Independent PDF table-extraction benchmark (2025), end-to-end F1 — arxiv.org/abs/2511.16134
9. PyMuPDF `find_tables()` documentation, `refine` argument — github.com/pymupdf/PyMuPDF/blob/main/docs/classes/page/tables.rst
10. TableFormer, the Docling table model (2022) — arxiv.org/abs/2203.01017
11. Camelot v2.0.0 release notes — github.com/camelot-dev/camelot/releases/tag/v2.0.0
12. MinerU2.5 report (2025) — arxiv.org/abs/2509.22186
13. PubTables-1M, Table-Transformer and GriTS (2021) — arxiv.org/abs/2110.00061
14. READoc reading-order and parsing benchmark (2024) — arxiv.org/abs/2409.05137

---

*Snapshot 2026-06; born-digital PDF rows and benchmark block re-checked
2026-12. Tools age; verdicts don't transfer across years. Re-run the rubric
before adopting anything from this page.*
