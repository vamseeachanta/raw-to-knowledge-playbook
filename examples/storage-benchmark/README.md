# Storage benchmark: CSV files, event log or SQLite in git?

This script measures how three ways of storing extracted tables and review
status behave in git. The data is synthetic. It needs only Python and git.

```bash
uv run storage_benchmark.py --check          # merge behavior only, asserts the results (CI)
uv run storage_benchmark.py --tables 2000    # adds size and speed, prints JSON
uv run storage_benchmark.py --tables 23147 --queue-rows 23147   # figures in doc 22; about 10 minutes
```

**Queue test.** Two branches change the same queue and are merged. The check
asserts that a CSV with git's `union` merge doubles every row when both branches
rewrite the file, that a log of events merges correctly, and that SQLite gives a
conflict.

**Table test.** The same tables are stored as one CSV each and as one SQLite
file. The script compares size, commit time, scan time, and what one changed
cell looks like in a diff.

Timings depend on the machine, and on Windows the first commit of many files is
slow. Merge results and diffs do not depend on the machine.

Conclusions are in [doc 22](../../docs/22-storage-architecture.md).
