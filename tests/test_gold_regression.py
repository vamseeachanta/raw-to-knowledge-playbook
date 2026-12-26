"""Tests for the gold-set regression corpus of the confidence programme (issue #33).

The regression corpus is the committed baseline ``gold/regression-baseline.json``:
one row per gold case with the scores the lane gave on it. A change to a lane is
re-scored against the same gold cases and compared with that baseline, so a lost
value, a new wrong value or a removed case fails instead of passing unseen.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RESOURCES = REPO_ROOT / "skills" / "format-coverage-ledger" / "resources"
BASELINE = REPO_ROOT / "skills" / "format-coverage-ledger" / "gold" / "regression-baseline.json"
sys.path.insert(0, str(RESOURCES))

from gold_regression import compare, current_rows, load_baseline  # noqa: E402


class GoldRegressionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.current = current_rows()
        cls.baseline = load_baseline(BASELINE)

    def test_committed_baseline_holds_every_gold_case(self) -> None:
        self.assertEqual(sorted(self.baseline), sorted(self.current))
        self.assertEqual(len(self.baseline), 5)

    def test_main_passes_against_the_committed_baseline(self) -> None:
        result = compare(self.baseline, self.current)
        self.assertTrue(result["passed"], result["findings"])
        self.assertEqual([f for f in result["findings"] if f["kind"] != "source_changed"], [])

    def test_baseline_scores_are_the_pinned_scorer_results(self) -> None:
        pinned = {
            "xlsx-formula-synthetic-01": (5, 7),
            "pptx-diagram-synthetic-01": (6, 7),
            "msg-attachment-synthetic-01": (26, 26),
            "docx-text-table-synthetic-01": (16, 16),
            "pdf-text-synthetic-01": (6, 7),
        }
        for case_id, (matched, expected) in pinned.items():
            with self.subTest(case=case_id):
                row = self.baseline[case_id]
                self.assertEqual((row["matched"], row["expected"]), (matched, expected))
                self.assertEqual(row["wrong_value"], 0)

    def test_a_lost_value_is_a_regression(self) -> None:
        current = copy.deepcopy(self.current)
        row = current["docx-text-table-synthetic-01"]
        row["matched"] -= 1
        row["missing"] += 1
        result = compare(self.baseline, current)
        self.assertFalse(result["passed"])
        kinds = {(f["case_id"], f["kind"]) for f in result["findings"]}
        self.assertIn(("docx-text-table-synthetic-01", "regressed"), kinds)

    def test_a_new_wrong_value_is_a_regression_even_with_the_same_match_count(self) -> None:
        current = copy.deepcopy(self.current)
        row = current["pdf-text-synthetic-01"]
        row["abstained"] -= 1
        row["wrong_value"] += 1
        row["stated"] += 1
        result = compare(self.baseline, current)
        self.assertFalse(result["passed"])
        finding = next(f for f in result["findings"] if f["kind"] == "regressed")
        self.assertIn("wrong_value", finding["fields"])

    def test_a_removed_case_and_an_unbaselined_case_both_fail(self) -> None:
        current = copy.deepcopy(self.current)
        moved = current.pop("xlsx-formula-synthetic-01")
        current["xlsx-formula-synthetic-02"] = dict(moved, case_id="xlsx-formula-synthetic-02")
        result = compare(self.baseline, current)
        self.assertFalse(result["passed"])
        kinds = {(f["case_id"], f["kind"]) for f in result["findings"]}
        self.assertIn(("xlsx-formula-synthetic-01", "removed"), kinds)
        self.assertIn(("xlsx-formula-synthetic-02", "unbaselined"), kinds)

    def test_an_edited_gold_answer_fails_until_the_baseline_is_updated(self) -> None:
        current = copy.deepcopy(self.current)
        current["msg-attachment-synthetic-01"]["expected_json_sha256"] = "0" * 64
        result = compare(self.baseline, current)
        self.assertFalse(result["passed"])
        self.assertIn(("msg-attachment-synthetic-01", "gold_changed"),
                      {(f["case_id"], f["kind"]) for f in result["findings"]})

    def test_an_improvement_passes_and_is_reported(self) -> None:
        current = copy.deepcopy(self.current)
        row = current["pptx-diagram-synthetic-01"]
        row["matched"] += 1
        row["missing"] -= 1
        row["stated"] += 1
        result = compare(self.baseline, current)
        self.assertTrue(result["passed"], result["findings"])
        self.assertIn(("pptx-diagram-synthetic-01", "improved"),
                      {(f["case_id"], f["kind"]) for f in result["findings"]})

    def test_changed_source_bytes_alone_are_reported_not_failed(self) -> None:
        current = copy.deepcopy(self.current)
        current["pdf-text-synthetic-01"]["case_file_sha256"] = "f" * 64
        result = compare(self.baseline, current)
        self.assertTrue(result["passed"], result["findings"])
        self.assertIn(("pdf-text-synthetic-01", "source_changed"),
                      {(f["case_id"], f["kind"]) for f in result["findings"]})

    def test_cli_passes_on_main_and_update_writes_a_baseline(self) -> None:
        script = RESOURCES / "gold_regression.py"
        run = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertTrue(json.loads(run.stdout)["passed"])
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "baseline.json"
            update = subprocess.run([sys.executable, str(script), "--update", "--baseline", str(target)],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(update.returncode, 0, update.stdout + update.stderr)
            self.assertEqual(load_baseline(target), load_baseline(BASELINE))


if __name__ == "__main__":
    unittest.main()
