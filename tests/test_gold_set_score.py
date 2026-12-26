"""Tests for the gold-set scorer of the confidence programme (issue #33).

The scorer compares a lane's extraction against hand-verified expectations and
reports value precision and recall. The gold case here is a synthetic workbook
whose expected formulas were written by hand from its construction, so no corpus
file is needed and the expectation does not come from the lane under test.
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO_ROOT = Path(__file__).resolve().parents[1]
RESOURCES = REPO_ROOT / "skills" / "format-coverage-ledger" / "resources"
GOLD_DIR = REPO_ROOT / "skills" / "format-coverage-ledger" / "gold" / "xlsx-formula-synthetic-01"
sys.path.insert(0, str(RESOURCES))
sys.path.insert(0, str(GOLD_DIR))

from gold_set_score import score_items, score_xlsx_formula_case  # noqa: E402
from build_workbook import build_workbook  # noqa: E402


def item(sheet: str, cell: str, value: str | None) -> dict:
    return {"sheet": sheet, "cell": cell, "value": value}


class ScoreItemsTest(unittest.TestCase):
    def test_exact_match_scores_one(self) -> None:
        expected = [item("S", "A1", "B1*2"), item("S", "A2", "SUM(B1:B4)")]
        result = score_items(expected, list(expected))
        self.assertEqual(result["matched"], 2)
        self.assertEqual(result["precision"], 1.0)
        self.assertEqual(result["recall"], 1.0)

    def test_wrong_value_counts_against_both(self) -> None:
        expected = [item("S", "A1", "B1*2"), item("S", "A2", "B2*2")]
        actual = [item("S", "A1", "B1*2"), item("S", "A2", "B2*3")]
        result = score_items(expected, actual)
        self.assertEqual(result["precision"], 0.5)
        self.assertEqual(result["recall"], 0.5)
        self.assertEqual(result["wrong_value"], [
            {"key": ["S", "A2"], "expected": "B2*2", "actual": "B2*3"}])

    def test_missing_and_extra_are_listed(self) -> None:
        expected = [item("S", "A1", "X"), item("S", "A2", "Y")]
        actual = [item("S", "A1", "X"), item("S", "C9", "Z")]
        result = score_items(expected, actual)
        self.assertEqual(result["missing"], [["S", "A2"]])
        self.assertEqual(result["extra"], [["S", "C9"]])
        self.assertEqual(result["precision"], 0.5)
        self.assertEqual(result["recall"], 0.5)

    def test_abstention_lowers_recall_not_precision(self) -> None:
        expected = [item("S", "A1", "X"), item("S", "A2", "Y")]
        actual = [item("S", "A1", "X"), item("S", "A2", None)]
        result = score_items(expected, actual)
        self.assertEqual(result["abstained"], [["S", "A2"]])
        self.assertEqual(result["precision"], 1.0)
        self.assertEqual(result["recall"], 0.5)

    def test_zero_denominator_is_not_established(self) -> None:
        result = score_items([], [])
        self.assertIsNone(result["precision"])
        self.assertIsNone(result["recall"])
        self.assertIn("not established", result["notes"]["precision"])
        self.assertIn("not established", result["notes"]["recall"])

    def test_duplicate_key_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            score_items([item("S", "A1", "X"), item("S", "A1", "Y")], [])
        with self.assertRaises(ValueError):
            score_items([], [item("S", "A1", "X"), item("S", "A1", "X")])

    def test_boolean_or_number_value_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            score_items([item("S", "A1", True)], [])
        with self.assertRaises(ValueError):
            score_items([], [item("S", "A1", 3)])


class XlsxFormulaGoldCaseTest(unittest.TestCase):
    def test_synthetic_case_scores_follower_loss(self) -> None:
        gold = json.loads((GOLD_DIR / "expected.json").read_text(encoding="utf-8"))
        with TemporaryDirectory() as tmp:
            workbook = build_workbook(Path(tmp) / "case.xlsx")
            result = score_xlsx_formula_case(gold, workbook)
        # Seven formulas are expected; the two shared-formula followers are
        # reported by the lane as not established, so recall is 5/7 and every
        # value the lane does state is correct.
        self.assertEqual(result["expected_count"], 7)
        self.assertEqual(result["matched"], 5)
        self.assertEqual(result["precision"], 1.0)
        self.assertAlmostEqual(result["recall"], 5 / 7)
        self.assertEqual(result["abstained"], [["Loads", "C4"], ["Loads", "C5"]])
        self.assertEqual(result["wrong_value"], [])
        self.assertEqual(result["case_id"], "xlsx-formula-synthetic-01")
        self.assertEqual(len(result["workbook_sha256"]), 64)

    def test_build_is_byte_reproducible(self) -> None:
        with TemporaryDirectory() as tmp:
            first = build_workbook(Path(tmp) / "a.xlsx").read_bytes()
            second = build_workbook(Path(tmp) / "b.xlsx").read_bytes()
        self.assertEqual(first, second)

    def test_package_opens_as_a_standard_workbook(self) -> None:
        import zipfile
        with TemporaryDirectory() as tmp:
            with zipfile.ZipFile(build_workbook(Path(tmp) / "case.xlsx")) as archive:
                rels = archive.read("_rels/.rels").decode("utf-8")
                types = archive.read("[Content_Types].xml").decode("utf-8")
        self.assertIn('Target="xl/workbook.xml"', rels)
        self.assertIn("relationships/officeDocument", rels)
        self.assertIn("spreadsheetml.sheet.main+xml", types)
        self.assertEqual(types.count("spreadsheetml.worksheet+xml"), 2)

    def test_cli_prints_score(self) -> None:
        with TemporaryDirectory() as tmp:
            workbook = build_workbook(Path(tmp) / "case.xlsx")
            completed = subprocess.run(
                [sys.executable, str(RESOURCES / "gold_set_score.py"),
                 "--gold", str(GOLD_DIR / "expected.json"), "--xlsx", str(workbook)],
                capture_output=True, text=True, check=True)
        result = json.loads(completed.stdout)
        self.assertEqual(result["matched"], 5)
        self.assertNotIn(tmp, completed.stdout)


if __name__ == "__main__":
    unittest.main()
