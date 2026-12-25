# Raw-to-Knowledge Playbook

## Objective

The public method for turning raw archives into knowledge; it shows how we work.

- Serves: Reach
- Measure: Archives turned into knowledge by the method.
- Ecosystem objective: watch real-world work, help with the Deckhand MCP, reach people, do the work, offer paid support, and improve every cycle.
- Seamless rule: each repository states what it hands to the next layer and one measure. Work that moves neither this repository's measure nor an ecosystem objective's measure waits.

A method for turning raw source archives (PDFs, scans, Office files, CSV, solver decks, images) into verified, citable, searchable knowledge. Extract with deterministic tools, verify with vision models, and treat every extraction as `provisional` until a check promotes it.

Start with [`QUICKSTART.md`](QUICKSTART.md). It runs an extract, provisional, verify, promote loop on one table in about 15 minutes, using [`examples/minimal-ingest/`](examples/minimal-ingest/) (one permissive dependency, offline).

## What the evidence says

Read [doc 20](docs/20-measured-outcomes.md) before adopting this. Extraction is fast and near-total. Verification is the bottleneck.

| Measure (as of 2026-06) | Value |
|---|---|
| Wiki pages produced | about 24,000 |
| Tables extracted to CSV | about 18,300 |
| Tables verified cell by cell (80+ vision batches) | about 450 |
| Tables resolved | about 10%, of which about 47% were correctly rejected as non-tables |
| Source documents fully resolved | about 2%, by deliberate prioritisation |
| Mean information capture on Office archives | about 64%, with losses in formula workbooks, attachments and diagram decks |

## Core rules

1. Deterministic tools do the bulk extraction. PDF-to-text libraries reproduced 100% of source text in seconds. LLM extraction of the same document reached about 2% coverage.
2. Everything auto-extracted is `provisional` until verified. Auto-parsed tables are often structurally consistent but wrong in value.
3. LLMs verify, route and review. Vision models compare rendered pages with extracted CSVs cell by cell, and reviewer agents audit pipeline code.

For frozen formats (PDF) the target is content. For live formats (Excel, Word, PowerPoint) the pipeline also extracts calculation logic and report structure (docs 01 and 09). Imagery is described or interpreted, never copied (doc 11).

## Document map

| Doc | Contents |
|---|---|
| [docs/01-document-taxonomy.md](docs/01-document-taxonomy.md) | Document types, extraction levels, storage forms, method |
| [docs/02-pipeline-architecture.md](docs/02-pipeline-architecture.md) | Reference architecture: dispatcher, state machine, union-merge, PR batching |
| [docs/03-verification-playbook.md](docs/03-verification-playbook.md) | The vision-verification loop: batch selection, verdicts, status lifecycle |
| [docs/04-failure-modes.md](docs/04-failure-modes.md) | 16 documented failure modes, with causes and mitigations |
| [docs/05-good-practices.md](docs/05-good-practices.md) | Numbered catalog of practices (the living core of the repo) |
| [docs/06-multi-agent-orchestration.md](docs/06-multi-agent-orchestration.md) | Splitting work across agent providers; concurrency, adversarial review |
| [docs/07-data-governance.md](docs/07-data-governance.md) | Provenance, licensing firewall, public/private routing, citations |
| [docs/08-skills-catalog.md](docs/08-skills-catalog.md) | Reusable agent skills and how they are structured |
| [docs/09-office-formats.md](docs/09-office-formats.md) | Excel, Word, PowerPoint: extract calculation logic and report formats, not only content |
| [docs/10-structured-data-and-model-files.md](docs/10-structured-data-and-model-files.md) | CSV and solver ASCII formats: dialect probing, convention sidecars, deck round-trips |
| [docs/11-imagery-and-scans.md](docs/11-imagery-and-scans.md) | Photos (described, not extracted) and scans (OCR as labelled interpretation) |
| [docs/12-tooling-landscape.md](docs/12-tooling-landscape.md) | Vetted open-source tooling per lane, with a licence trust rubric |
| [docs/13-lane-flowcharts.md](docs/13-lane-flowcharts.md) | One flowchart per raw data type (master router and 10 lanes, Mermaid) |
| [docs/14-chunking-and-embedding.md](docs/14-chunking-and-embedding.md) | Structure-aware chunking, the embedding numeracy gap, carrying `parse_status` into chunks |
| [docs/15-retrieval-evaluation.md](docs/15-retrieval-evaluation.md) | Answer-side trust gate: faithfulness and citation metrics, golden sets, per-tick regression eval |
| [docs/16-corpus-lifecycle.md](docs/16-corpus-lifecycle.md) | Incremental re-ingestion: two-level identity, supersede-by-append, hash-keyed invalidation |
| [docs/17-cost-economics.md](docs/17-cost-economics.md) | Verification-budget model: $/page by lane, vision-verify ROI, a worksheet |
| [docs/18-security-and-pii.md](docs/18-security-and-pii.md) | Data-egress firewall: fail-closed hosted-VLM routing, retention, negative-assertion audit ledger |
| [docs/19-trust-boundary-and-private-mode.md](docs/19-trust-boundary-and-private-mode.md) | What copyrighted or confidential content may enter the repo, and the private-mode posture |
| [docs/20-measured-outcomes.md](docs/20-measured-outcomes.md) | **Read first.** Measured completion and success rates per document type |
| [docs/21-cad-and-brep-geometry.md](docs/21-cad-and-brep-geometry.md) | CAD geometry and 2D drawings: header detection, round-trip invariant oracle, BOM trees |
| [docs/22-storage-architecture.md](docs/22-storage-architecture.md) | Where to store ingested knowledge: text in git, an event log, SQLite or Parquet as derived copies |

## Research program

Open questions are research briefs in the issues. [Epic #1](https://github.com/vamseeachanta/raw-to-knowledge-playbook/issues/1) fans out to one issue per raw format (#2 to #11) plus the knowledge-store formats assessment (#12). Each brief has a baseline, research questions and the expected deliverable. Claims need primary-source or benchmark evidence, licences are screened with the [doc 12](docs/12-tooling-landscape.md) rubric, and findings land as PRs against the lane docs.

## Contributing and checks

See [CONTRIBUTING.md](CONTRIBUTING.md) for how entries are added. Checks, from the repo root:

```sh
python3 skills/validate_skill.py
python3 scripts/security/public_surface_safety_scan.py --all-tracked-public-surfaces
python3 -m unittest discover -s tests
```

## Audience and licence

For engineers who want a private document corpus usable by LLMs, with verifiable fidelity and clean provenance, without committing copyrighted source or trusting raw model output.

Documentation: CC-BY-4.0. Code snippets: MIT.
