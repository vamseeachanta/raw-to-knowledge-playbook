"""Re-score every gold case and compare it with the committed baseline (issue #33).

Why this exists
---------------
``lane_maturity.py`` rates each lane from its gold cases on every run, but a
rating of level 1 does not move when a lane loses a value it used to capture.
This regression corpus keeps the scores each lane gave on each gold case in
``../gold/regression-baseline.json``. A change to a lane is re-scored against the
same gold cases and compared with that baseline, so a lost value fails instead
of passing unseen.

Comparison, per gold case (keyed by ``case_id``)
------------------------------------------------
- ``regressed`` (fails): fewer ``matched`` values, or more ``wrong_value``,
  ``extra`` or ``missing`` items than the baseline. ``extra`` is
  ``stated - matched - wrong_value``. ``fields`` names each one that moved.
- ``removed`` (fails): a baseline case the run no longer scores.
- ``unbaselined`` (fails): a scored case the baseline does not hold. A new gold
  case joins the corpus only by an explicit ``--update``.
- ``gold_changed`` (fails): the case's ``expected.json`` differs from the one
  the baseline was taken on (sha256 of its canonical JSON), so the scores are not
  like for like.
- ``improved`` (passes): more ``matched`` values, or fewer ``wrong_value``,
  ``extra`` or ``missing`` items, with nothing worse. The report says to run
  ``--update`` so the next comparison starts from the better score.
- ``source_changed`` (passes): the built gold source has other bytes than when
  the baseline was taken. Byte-identical builds are shown within one environment
  only (see ``lane_maturity.py``); across Python versions and platforms they are
  not established, so this is reported, not failed.

The baseline is evidence of what the lanes did on synthetic gold cases. It says
nothing about real office files; that needs a cleared real-document gold case.

Usage
-----
``python3 gold_regression.py`` prints the comparison as JSON and exits 1 on any
failing finding. ``--update`` writes the current scores as the baseline instead
(``--baseline PATH`` to write elsewhere). Standard library only. The output names
sources by sha256, never by host path.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

RESOURCES = Path(__file__).resolve().parent
sys.path.insert(0, str(RESOURCES))

import lane_maturity  # noqa: E402

__all__ = ["BASELINE_PATH", "FAILING", "compare", "current_rows", "load_baseline", "write_baseline"]

BASELINE_PATH = lane_maturity.GOLD_ROOT / "regression-baseline.json"
FIELDS = ("lane", "case_id", "expected_json_sha256", "case_file_sha256",
          "matched", "expected", "stated", "abstained", "wrong_value", "missing")
FAILING = frozenset({"regressed", "removed", "unbaselined", "gold_changed"})
# Counts where a higher number is worse; ``matched`` is the one where it is better.
WORSE_IF_HIGHER = ("wrong_value", "extra", "missing")


def current_rows() -> dict[str, dict[str, Any]]:
    """Score every gold case of every lane now, keyed by case id."""
    rows: dict[str, dict[str, Any]] = {}
    for spec in lane_maturity.LANES:
        dirs = lane_maturity.gold_dirs_for(spec)
        gold_sha = {}
        for folder in dirs:
            gold = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
            gold_sha[gold["case_id"]] = _canonical_sha256(gold)
        for case in lane_maturity.assess_lane(spec, dirs)["cases"]:
            case_id = case["case_id"]
            if case_id in rows:
                raise ValueError(f"gold case id {case_id!r} is used twice")
            row = {"lane": spec.lane, "expected_json_sha256": gold_sha[case_id], **case}
            rows[case_id] = {field: row[field] for field in FIELDS}
    return rows


def load_baseline(path: str | Path = BASELINE_PATH) -> dict[str, dict[str, Any]]:
    """Read a baseline file into rows keyed by case id."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = {row["case_id"]: row for row in data["cases"]}
    if len(rows) != len(data["cases"]):
        raise ValueError("baseline holds a case id twice")
    return rows


def write_baseline(rows: dict[str, dict[str, Any]], path: str | Path = BASELINE_PATH) -> None:
    """Write ``rows`` as the baseline, cases in id order."""
    data = {
        "corpus": "gold-set regression baseline, issue #33",
        "compare_with": "skills/format-coverage-ledger/resources/gold_regression.py",
        "cases": [rows[key] for key in sorted(rows)],
    }
    Path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def compare(baseline: dict[str, dict[str, Any]], current: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Compare current scores with the baseline and list the findings."""
    findings: list[dict[str, Any]] = []
    for case_id in sorted(set(baseline) - set(current)):
        findings.append({"case_id": case_id, "kind": "removed"})
    for case_id in sorted(set(current) - set(baseline)):
        findings.append({"case_id": case_id, "kind": "unbaselined"})
    for case_id in sorted(set(baseline) & set(current)):
        base, now = baseline[case_id], current[case_id]
        if base["expected_json_sha256"] != now["expected_json_sha256"]:
            findings.append({"case_id": case_id, "kind": "gold_changed"})
            continue
        if base["case_file_sha256"] != now["case_file_sha256"]:
            findings.append({"case_id": case_id, "kind": "source_changed"})
        worse, better = _moved(base, now)
        if worse:
            findings.append({"case_id": case_id, "kind": "regressed", "fields": worse})
        elif better:
            findings.append({"case_id": case_id, "kind": "improved", "fields": better,
                             "action": "run gold_regression.py --update"})
    passed = not any(f["kind"] in FAILING for f in findings)
    return {"passed": passed, "cases_compared": len(set(baseline) & set(current)), "findings": findings}


def _moved(base: dict[str, Any], now: dict[str, Any]) -> tuple[dict[str, list[int]], dict[str, list[int]]]:
    """Fields that got worse and fields that got better, each as [baseline, now]."""
    worse: dict[str, list[int]] = {}
    better: dict[str, list[int]] = {}
    if now["matched"] < base["matched"]:
        worse["matched"] = [base["matched"], now["matched"]]
    elif now["matched"] > base["matched"]:
        better["matched"] = [base["matched"], now["matched"]]
    for field in WORSE_IF_HIGHER:
        old, new = _count(base, field), _count(now, field)
        if new > old:
            worse[field] = [old, new]
        elif new < old:
            better[field] = [old, new]
    return worse, better


def _count(row: dict[str, Any], field: str) -> int:
    if field == "extra":
        return row["stated"] - row["matched"] - row["wrong_value"]
    return row[field]


def _canonical_sha256(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline", default=str(BASELINE_PATH), help="baseline file to read or write")
    parser.add_argument("--update", action="store_true", help="write the current scores as the baseline")
    args = parser.parse_args(argv)
    rows = current_rows()
    if args.update:
        write_baseline(rows, args.baseline)
        json.dump({"updated": True, "cases": len(rows)}, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    result = compare(load_baseline(args.baseline), rows)
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
