# Knowledge-Store Storage Architecture: How Ingested Knowledge Should Be Saved

**Keep reviewed knowledge as text in git: Markdown pages with checked
frontmatter, and one CSV per table. Store review status as an append-only event
log, not as a table that gets rewritten. Build a SQLite or Parquet copy from
that text for queries, and never edit the copy by hand.**

This page tests the current storage forms of [doc 01](01-document-taxonomy.md):
landing pages with part files of about 120 KB, per-table CSVs, and append-only
queues with a union merge. Any replacement must keep the provenance chain of
[doc 07](07-data-governance.md), including its rule that a citation fails when
its source record is missing.

Research question and scope: **issue #12**. External sources are linked where
they are used. Storage figures marked *measured* come from
[`examples/storage-benchmark`](https://github.com/vamseeachanta/raw-to-knowledge-playbook/tree/main/examples/storage-benchmark),
run with synthetic data at the size of our real queue: 23,147 tables
([doc 20](20-measured-outcomes.md)).

## 1. Decision matrix

"Source" means the store people review and edit. "Derived" means a copy built
by a script, which can be deleted and rebuilt.

| Store | Scale that suits it | Review in a pull request | An agent can edit it safely | Search and query | Provenance and status per record | Role |
|---|---|---|---|---|---|---|
| Markdown + frontmatter in git | 10³ to 10⁵ pages, split into folders | Yes, line by line | Yes | Text search only | Yes, in frontmatter | **Source** for pages |
| One CSV per table | 10³ to 10⁴ per folder set | Yes, cell by cell | Yes | Slow across many tables | In the queue and a sidecar, not in the CSV | **Source** for tables |
| JSONL event log | 10⁶ events, split by domain | Yes, one line per event | Yes: append only | Needs a replay step | Yes, in every event | **Source** for review status |
| SQLite, one file | Millions of rows | No: git sees a binary file | Yes, through SQL, by one writer | Very good, includes keyword search | Yes, as columns | **Derived** query copy |
| Parquet files | Best at 100 MB to 10 GB per file ([DuckDB guide](https://duckdb.org/docs/2.0/guides/performance/file_formats.html)) | No | No: rewritten as a whole | Very good for scans | Yes, as columns | **Derived** analysis copy |
| DuckDB over Parquet or CSV | As above | Not a store | Not a store | Very good | From the files it reads | Query engine |
| LanceDB or another vector store | Millions of chunks | No | No | Similarity search | Yes, if copied in as fields | **Derived** search index |
| Property graph | Depends on the extraction | No | Poor | Linked questions | Only if every edge keeps its source | **Not now** (section 7) |

A store that cannot carry the source, the version and the review status of each
record is rejected as a source, however fast it is.

## 2. Where plain files stop paying

The limit is not the number of pages. It is what review and git can handle.

| Limit | Value | Source |
|---|---|---|
| Entries in one folder | 3,000 recommended | [GitHub](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits) |
| Files in one pull-request diff | 300 | Same page |
| Lines in one pull-request diff | 20,000, or 1 MB | Same page |
| Repository size | Under 1 GB advised, under 5 GB strongly advised | [GitHub](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github) |
| One file | Blocked above 100 MiB | Same page |

Measured with 23,147 tables of 20 rows and 5 columns:

| Action | One CSV per table | One SQLite file |
|---|--:|--:|
| Size of the data | 18.6 MB | 28.6 MB |
| First commit | 221 s | 0.8 s |
| `git status` | 0.10 s | 0.04 s |
| Read every table and count matching values | 2.3 s | 0.05 s |
| Change one cell: what the reviewer sees | 1 line removed, 1 added | "Binary file", no content |
| Change one cell: growth of `.git` before clean-up | 0.6 MB | 11.8 MB |
| Change one cell: growth after `git gc` | None | Under 2 kB |

*Timings are from one Windows machine that was also doing other work. They show
orders of magnitude. The byte counts and diffs do not depend on speed, though
they vary slightly with the git version.*

Three things follow:

1. **23,147 files are workable in git, but not in one folder.** The 0.6 MB
   growth for one changed cell is the list of a 23,147-entry folder being
   stored again. Split by domain and then by document.
2. **The query problem is real.** Scanning all tables took 45 times as long
   from CSV files. A derived SQLite copy solves it without giving up review.
3. **SQLite costs the review, not the disk space.** git stores its changes
   well after clean-up. What is lost is that a person can read the change.
   SQLite's own comparison tool, [`sqldiff`](https://www.sqlite.org/sqldiff.html),
   works outside the pull request only.

## 3. Queue and review status

The queue is where the current design fails. Failure classes B1 to B5 in
[doc 04](04-failure-modes.md) were all found in the shared CSV queue. B1, the
doubled rows, comes from rewriting it.

git's `union` merge keeps lines from both sides. Its manual warns that the
result may be in random order and says not to use it unless you understand the
effects ([gitattributes](https://git-scm.com/docs/gitattributes)). Measured
with two branches and 23,147 rows:

| Queue design | What the two branches did | Result of the merge |
|---|---|---|
| CSV, union merge | Each changed its own 10% of rows | Correct, 23,147 rows |
| CSV, union merge | Each also rewrote a note in every row | **46,294 rows: every row doubled, no conflict reported** (failure B1) |
| JSONL events, union merge | Each appended one event per decision | Correct after replay: all 4,628 decisions kept |
| SQLite | Each changed its own rows | Conflict. git cannot merge it, so one side's work must be redone |

The doubling is the worst case, where both branches rewrite every row. In the
real incident 46% of 38,600 rows were duplicates.

**Use an event log.** Each decision adds one line. Nothing is rewritten:

```json
{"event_id": "<hash of the other fields>", "table_id": "T000123", "at": "2026-12-18T10:00:00Z", "by": "<role>", "parse_status": "verified", "defect_class": null, "source_token": "<opaque source token>"}
```

- Current status is a replay: drop repeated `event_id` values, sort by `at`
  and then `event_id`, and take the last event for each table.
- Sort on replay, because a union merge does not keep the order.
- Two different final decisions on one table are a conflict. The replay lists
  them and keeps the table `provisional` until a person decides.
- JSON escapes line breaks inside text
  ([JSON Lines](https://jsonlines.org/)), which removes failure B4.
- A check in the pull request rejects any change that edits or deletes an
  existing line.
- `source_token` is an opaque reference. The digest of a private source file
  stays in the private record, as [doc 07](07-data-governance.md) requires; it
  never appears in a public log, table or chunk.

**What do mature tools do?** They split into two groups, and neither does both
jobs. Tools built on text files, such as Beancount, keep records reviewable.
Tools built for scale, such as DVC and Hugging Face datasets, keep the data
outside normal git files. [Dolt](https://docs.dolthub.com/introduction/what-is-dolt)
versions SQL tables with branches and merges. It is the one to pilot if the
event log stops being enough; no evidence was found of its changes being
reviewed inside GitHub pull requests.

## 4. Dataset payloads

Keep one CSV per table as the source, with its convention sidecar
([doc 10](10-structured-data-and-model-files.md)). Our queue holds 23,147
candidate tables, of which 8,411 passed the structure check.

Build one Parquet or SQLite copy for analysis. A table with its own columns
does not fit a shared schema, so store the copy in long form: `table_id`,
`row`, `column`, `value_text`, `value_number`, `unit`, `parse_status`,
`source_token`. Many tiny Parquet files would be the worst of both: not
reviewable, and far below the file size Parquet is designed for.

Do not put reviewed tables in Git LFS. LFS keeps a pointer in the repository
and the content elsewhere
([GitHub](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage)),
so the reviewer cannot read the change. LFS suits derived files that must
travel with the repository.

## 5. Chunk store

Chunking method is in [doc 14](14-chunking-and-embedding.md) and retrieval
quality in [doc 15](15-retrieval-evaluation.md). This section covers only where
chunks and vectors live.

**Treat the chunk store as disposable.** It is built from the pages and the
event log and stamped with the commit it was built from. Any store below will
do, so start with the simplest.

| Store | License and state (checked 2026-12) | Use it when |
|---|---|---|
| SQLite with FTS5, plus sqlite-vec | Public domain; sqlite-vec is Apache-2.0 and says it is pre-v1 with breaking changes expected | Default: one file, keyword and vector search together |
| LanceDB | Apache-2.0, frequent releases | The index no longer fits one machine's memory, or needs versions |
| Parquet | Apache-2.0 format | Moving chunks between tools; no search of its own |
| JSONL | Text | Test sets and debugging |

Each chunk carries `citation_id`, `parse_status`, `source_token` and the build
commit. A chunk without them is not loaded.

## 6. Frontmatter schema and citation IDs

1. Keep one JSON Schema per page type in the repository. Validate every changed
   page in the pull request. [`check-jsonschema`](https://github.com/python-jsonschema/check-jsonschema)
   does this once the frontmatter has been extracted to a file.
2. Put `schema_version` in each page. A change that breaks old pages raises the
   major number and ships with a script that updates them.
3. Reject unknown keys and unknown status values (failures B5 and B6).
4. Citation ID: `document@edition#content-hash`, using the two-level identity in
   [doc 16](16-corpus-lifecycle.md). The edition says what is cited; the hash
   proves which text was read. If the hash no longer matches, the citation
   fails.

No published evidence was found on how well frontmatter schemas work in
practice. These rules come from our own failure classes.

## 7. Knowledge graph: not yet

**Keep links between pages. Do not build an entity graph now.**

- The main GraphRAG paper reports gains for broad questions about a whole
  corpus, such as its main themes. Plain vector search gave the more direct
  answers ([Microsoft, 2024](https://arxiv.org/abs/2404.16130)).
- A later independent benchmark notes reports that graph methods often do worse
  than plain retrieval on real tasks. In its tests one graph method used about
  331,000 tokens of prompt per question, against 879 for plain retrieval.
  Building its graph from a 56,000-token book took about 655,000 tokens
  ([GraphRAG-Bench, 2025](https://arxiv.org/abs/2506.05690)).
- Engineering questions are mostly lookups: a clause, a value, an edition.

A small set of fixed, checked relations is different and cheap: *supersedes*,
*cites*, *derived from*. Keep these as frontmatter fields. Reopen the graph
question when logged failed questions (GP-45) show that users need answers that
follow three or more links.

## 8. When to change store

| Change | Trigger | Basis |
|---|---|---|
| Queue from CSV to event log | **Now**, for any queue that more than one branch can change | B1 to B5, and the measured doubling |
| Split a folder | It holds 3,000 entries | GitHub's recommended limit |
| Split a pull request | More than 300 files or 20,000 diff lines | GitHub's limits |
| Add a derived SQLite copy | A routine question reads more than 1,000 tables, or takes over 2 s | Estimate, from the measured 2.3 s scan |
| Add a derived Parquet copy | The SQLite copy passes 1 GB, or analysis tools need columns | Estimate |
| Move status events to a database | One domain passes 1 million events, or the replay takes over 10 s | Estimate |
| Move tables out of git | The repository passes 1 GB after `git gc` | GitHub's advice |
| Move chunks from SQLite to LanceDB | Search takes over 1 s at normal load | Estimate |

Record the trigger value when it is checked. Change the store in its own pull
request, and keep the old one until a replay gives identical results.

## Tooling verdicts (feed into doc 12)

| Tool | License | Verdict | Why |
|---|---|---|---|
| SQLite (with FTS5) | Public domain | **ADOPT, derived copies** | Fast, one file, no server. Not reviewable in a pull request |
| DuckDB | MIT | EVALUATE, query engine | Reads CSV and Parquet directly. Not yet tried in our pipeline |
| Parquet | Apache-2.0 | **ADOPT, derived copies** | Good for scans. Not reviewable |
| LanceDB / Lance | Apache-2.0 | EVALUATE | When SQLite search is too slow |
| sqlite-vec | Apache-2.0 | EVALUATE | Pre-v1; pin the version |
| Dolt | Apache-2.0 | EVALUATE | Only if the event log is outgrown |
| DVC | Apache-2.0 | STUDY | Suits large derived files; a pull request shows pointers |
| Git LFS | Not checked | Derived files only | Hides content from review |
| Microsoft GraphRAG | MIT | AVOID for now | Cost and evidence in section 7 |

## Candidate practices (need a pilot before minting as a GP)

- **Review status is an event log.** Append decisions; never rewrite them;
  compute the current state.
- **One reviewed source, any number of derived copies.** Each copy names the
  commit it came from and can be deleted.
- **Write the migration trigger down before the store hurts.** A number agreed
  early avoids a rushed change.
- **Sort on replay.** A union merge keeps lines, not their order.

*Snapshot 2026-12. Tools and limits change; re-run the doc 12 trust rubric
before adopting. The merge results can be reproduced with
`uv run storage_benchmark.py --check`.*
