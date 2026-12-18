# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Compare ways to store a verification queue and extracted tables in git.

Part 1 (queue): two branches change the same queue, then merge with git's `union` driver.
Part 2 (payload): the same tables stored as one CSV file each, and as one SQLite file.

All data is synthetic and seeded. Work happens in a temporary directory.

    uv run storage_benchmark.py --check           # part 1 only, asserts the merge results
    uv run storage_benchmark.py --tables 23147    # both parts, prints JSON
"""
import argparse
import csv
import io
import json
import os
import platform
import random
import shutil
import sqlite3
import statistics
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HEADER = ["table_id", "parse_status", "note"]


def git(repo, *args, ok=(0,)):
    cmd = ["git", "-C", str(repo), "-c", "user.name=bench", "-c", "user.email=bench@example.invalid",
           "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", "-c", "gc.auto=0", *args]
    run = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if run.returncode not in ok:
        raise RuntimeError(f"git {args[0]} failed: {run.stderr.strip()}")
    return run.stdout


def new_repo(path):
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    return path


def commit(repo, message):
    git(repo, "add", "--", ".")
    git(repo, "commit", "-q", "-m", message)


def write_rows(path, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(HEADER)
    writer.writerows(rows)
    path.write_bytes(buffer.getvalue().encode("utf-8"))


def read_rows(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return [row for row in csv.reader(handle)][1:]


def merge_two_branches(repo, base, branch_a, branch_b, driver):
    """Run base, then two diverging edits, then merge. Returns True when git reports a conflict."""
    if driver:
        (repo / ".gitattributes").write_bytes(f"queue.* merge={driver}\n".encode())
    base()
    commit(repo, "base")
    git(repo, "checkout", "-q", "-b", "a")
    branch_a()
    commit(repo, "a")
    git(repo, "checkout", "-q", "main")
    git(repo, "checkout", "-q", "-b", "b")
    branch_b()
    commit(repo, "b")
    git(repo, "merge", "-q", "--no-edit", "a", ok=(0, 1))
    return bool(git(repo, "ls-files", "-u").strip())


def queue_experiment(work, n_rows):
    """Both branches verify different rows; in the rewrite case one of them also touches every row."""
    ids = [f"T{i:06d}" for i in range(n_rows)]
    base_rows = [[i, "provisional", ""] for i in ids]
    a_done, b_done = set(ids[: n_rows // 10]), set(ids[-(n_rows // 10):])
    results = {}

    def verified(done, note=""):
        return [[i, "verified" if i in done else "provisional", note] for i in ids]

    def csv_case(name, rows_a, rows_b, driver):
        repo = new_repo(work / name)
        queue = repo / "queue.csv"
        conflict = merge_two_branches(repo, lambda: write_rows(queue, base_rows), lambda: write_rows(queue, rows_a),
                                      lambda: write_rows(queue, rows_b), driver)
        out = {"conflict": conflict}
        if not conflict:
            rows = read_rows(queue)
            out.update(rows=len(rows), duplicate_ids=len(rows) - len({r[0] for r in rows}))
        results[name] = out

    csv_case("csv_default_merge_edit_rows", verified(a_done), verified(b_done), None)
    csv_case("csv_union_merge_edit_rows", verified(a_done), verified(b_done), "union")
    csv_case("csv_union_merge_rewrite_all", verified(a_done, "triage-1"), verified(b_done, "triage-2"), "union")

    repo = new_repo(work / "jsonl_union_events")
    log = repo / "queue.jsonl"

    def append(done, author):
        with log.open("ab") as handle:
            for table_id in sorted(done):
                event = {"table_id": table_id, "parse_status": "verified", "by": author}
                handle.write((json.dumps(event, sort_keys=True) + "\n").encode())

    def base():
        log.write_bytes(b"".join((json.dumps({"table_id": i, "parse_status": "provisional", "by": "extract"},
                                             sort_keys=True) + "\n").encode() for i in ids))

    conflict = merge_two_branches(repo, base, lambda: append(a_done, "a"), lambda: append(b_done, "b"), "union")
    events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    state = {}
    for event in events:
        state[event["table_id"]] = event["parse_status"]
    results["jsonl_union_merge_events"] = {
        "conflict": conflict, "events": len(events), "rows_after_replay": len(state),
        "verified_after_replay": sum(v == "verified" for v in state.values()), "verified_expected": len(a_done | b_done)}

    repo = new_repo(work / "sqlite_queue")
    db = repo / "queue.sqlite"

    def update(done):
        con = sqlite3.connect(db)
        con.executemany("UPDATE queue SET parse_status='verified' WHERE table_id=?", [(i,) for i in sorted(done)])
        con.commit()
        con.close()

    def base_db():
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE queue(table_id TEXT PRIMARY KEY, parse_status TEXT, note TEXT)")
        con.executemany("INSERT INTO queue VALUES(?,?,?)", base_rows)
        con.commit()
        con.close()

    results["sqlite_default_merge"] = {
        "conflict": merge_two_branches(repo, base_db, lambda: update(a_done), lambda: update(b_done), None)}
    return results


def make_table(rng, n_rows=20, n_cols=5):
    return [[f"{rng.uniform(0, 1000):.3f}" for _ in range(n_cols)] for _ in range(n_rows)]


def timed(fn, repeats=5):
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - start)
    return round(statistics.median(samples), 4)


def git_dir_bytes(repo):
    return sum(f.stat().st_size for f in (repo / ".git").rglob("*") if f.is_file())


def payload_experiment(work, n_tables):
    rng = random.Random(12)
    tables = [make_table(rng) for _ in range(n_tables)]
    header = ["c1", "c2", "c3", "c4", "c5"]
    out = {"tables": n_tables, "rows_per_table": 20, "columns": 5}

    files = new_repo(work / "csv_files")
    data = files / "datasets"
    data.mkdir()
    for i, table in enumerate(tables):
        text = "\n".join([",".join(header)] + [",".join(r) for r in table]) + "\n"
        (data / f"T{i:06d}.csv").write_bytes(text.encode())

    single = new_repo(work / "sqlite_file")
    db = single / "tables.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE cells(table_id INTEGER, row INTEGER, c1 REAL, c2 REAL, c3 REAL, c4 REAL, c5 REAL,"
                " PRIMARY KEY(table_id, row)) WITHOUT ROWID")
    con.executemany("INSERT INTO cells VALUES(?,?,?,?,?,?,?)",
                    ([i, j, *map(float, r)] for i, t in enumerate(tables) for j, r in enumerate(t)))
    con.commit()
    con.close()

    def scan_csv():
        total = 0
        for path in sorted(data.iterdir()):
            with path.open(newline="", encoding="utf-8") as handle:
                total += sum(float(row["c1"]) > 900 for row in csv.DictReader(handle))
        return total

    def scan_sqlite():
        c = sqlite3.connect(db)
        try:
            return c.execute("SELECT count(*) FROM cells WHERE c1 > 900").fetchone()[0]
        finally:
            c.close()

    assert scan_csv() == scan_sqlite(), "the two stores must give the same answer"

    def edit_csv():
        path = data / "T000007.csv"
        lines = path.read_text(encoding="utf-8").splitlines()
        lines[3] = "0.001," + lines[3].split(",", 1)[1]
        path.write_bytes(("\n".join(lines) + "\n").encode())

    def edit_sqlite():
        c = sqlite3.connect(db)
        c.execute("UPDATE cells SET c1=0.001 WHERE table_id=7 AND row=2")
        c.commit()
        c.close()

    for name, repo, edit, scan in (("csv_files", files, edit_csv, scan_csv), ("sqlite", single, edit_sqlite, scan_sqlite)):
        start = time.perf_counter()
        commit(repo, "base")
        first_commit = round(time.perf_counter() - start, 2)
        worktree = sum(f.stat().st_size for f in repo.rglob("*") if f.is_file() and ".git" not in f.parts)
        status = timed(lambda: git(repo, "status", "--porcelain"))
        full_scan = timed(scan, repeats=3)
        git(repo, "gc", "-q", "--prune=now")
        before = git_dir_bytes(repo)
        edit()
        numstat = git(repo, "diff", "--numstat").split("\t")[:2]
        commit(repo, "edit one cell")
        loose = git_dir_bytes(repo) - before
        git(repo, "gc", "-q", "--prune=now")
        out[name] = {"files": sum(1 for f in repo.rglob("*") if f.is_file() and ".git" not in f.parts),
                     "data_bytes": worktree, "first_commit_s": first_commit, "git_status_s": status,
                     "full_scan_s": full_scan, "one_cell_edit_diff_added_removed": numstat,
                     "one_cell_edit_git_growth_bytes": loose,
                     "one_cell_edit_git_growth_after_gc_bytes": git_dir_bytes(repo) - before}
    return out


def check(queue):
    n, tenth = 1000, 100
    assert queue["csv_default_merge_edit_rows"] == {"conflict": False, "rows": n, "duplicate_ids": 0}
    assert queue["csv_union_merge_edit_rows"] == {"conflict": False, "rows": n, "duplicate_ids": 0}
    assert queue["csv_union_merge_rewrite_all"]["duplicate_ids"] == n, "every rewritten row should be duplicated"
    events = queue["jsonl_union_merge_events"]
    assert not events["conflict"] and events["rows_after_replay"] == n
    assert events["verified_after_replay"] == events["verified_expected"] == 2 * tenth
    assert queue["sqlite_default_merge"]["conflict"], "git cannot merge two edits of one binary file"


def remove_tree(path):
    def retry(func, target, _):
        os.chmod(target, stat.S_IWRITE)  # git marks object files read-only, which blocks deletion on Windows
        func(target)
    shutil.rmtree(path, onerror=retry)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="run part 1 on 1,000 rows and assert the results")
    parser.add_argument("--tables", type=int, default=2000)
    parser.add_argument("--queue-rows", type=int, default=10000)
    args = parser.parse_args()
    work = Path(tempfile.mkdtemp(prefix="storage-benchmark-"))
    try:
        result = {"queue": queue_experiment(work / "queue", 1000 if args.check else args.queue_rows)}
        if args.check:
            check(result["queue"])
            print("PASS: queue merge results are as documented")
            return 0
        result["payload"] = payload_experiment(work / "payload", args.tables)
        result["environment"] = {"os": platform.system(), "python": platform.python_version(),
                                 "sqlite": sqlite3.sqlite_version, "git": git(work, "--version").strip()}
        print(json.dumps(result, indent=2))
        return 0
    finally:
        remove_tree(work)


if __name__ == "__main__":
    sys.exit(main())
