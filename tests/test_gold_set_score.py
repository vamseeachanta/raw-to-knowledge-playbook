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
PPTX_GOLD_DIR = REPO_ROOT / "skills" / "format-coverage-ledger" / "gold" / "pptx-diagram-synthetic-01"
MSG_GOLD_DIR = REPO_ROOT / "skills" / "format-coverage-ledger" / "gold" / "msg-attachment-synthetic-01"
sys.path.insert(0, str(RESOURCES))
sys.path.insert(0, str(GOLD_DIR))
sys.path.insert(0, str(PPTX_GOLD_DIR))
sys.path.insert(0, str(MSG_GOLD_DIR))

from gold_set_score import (  # noqa: E402
    msg_items,
    pptx_items,
    score_items,
    score_msg_case,
    score_pptx_case,
    score_xlsx_formula_case,
)
from build_workbook import build_workbook  # noqa: E402
from build_deck import build_deck  # noqa: E402
from build_message import build_message  # noqa: E402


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


class PptxGoldCaseTest(unittest.TestCase):
    def test_synthetic_case_scores_unglued_connector_loss(self) -> None:
        gold = json.loads((PPTX_GOLD_DIR / "expected.json").read_text(encoding="utf-8"))
        with TemporaryDirectory() as tmp:
            deck = build_deck(Path(tmp) / "case.pptx")
            result = score_pptx_case(gold, deck)
        # Seven items are expected: two connectors, three chart points and two
        # notes paragraphs. The connector whose end is drawn up to the pump but
        # not glued to it is reported by the lane as not established, so recall
        # is 6/7 and every value the lane does state is correct.
        self.assertEqual(result["expected_count"], 7)
        self.assertEqual(result["matched"], 6)
        self.assertEqual(result["precision"], 1.0)
        self.assertAlmostEqual(result["recall"], 6 / 7)
        self.assertEqual(result["abstained"], [["1", "connector", "Flow 2"]])
        self.assertEqual(result["wrong_value"], [])
        self.assertEqual(result["extra"], [])
        self.assertEqual(result["missing"], [])
        self.assertEqual(result["case_id"], "pptx-diagram-synthetic-01")
        self.assertEqual(len(result["deck_sha256"]), 64)

    def test_lane_mismatch_is_refused(self) -> None:
        gold = json.loads((GOLD_DIR / "expected.json").read_text(encoding="utf-8"))
        with TemporaryDirectory() as tmp:
            deck = build_deck(Path(tmp) / "case.pptx")
            with self.assertRaises(ValueError):
                score_pptx_case(gold, deck)

    def test_items_name_unnamed_series_and_uncategorised_points(self) -> None:
        capture = {"slides": [{"number": 3, "connectors": [], "notes": None, "charts": [
            {"name": "Chart 7", "series": [
                {"index": 0, "name_cache": [], "categories_cache": [], "values_cache": ["4", "5"]}]}]}]}
        self.assertEqual(pptx_items(capture), [
            {"slide": "3", "kind": "chart", "key": "Chart 7/series 0/point 0", "value": "4"},
            {"slide": "3", "kind": "chart", "key": "Chart 7/series 0/point 1", "value": "5"},
        ])

    def test_slide_with_missing_part_gives_no_items(self) -> None:
        capture = {"slides": [{"number": 1, "part": None, "note": "not established"}]}
        self.assertEqual(pptx_items(capture), [])

    def test_deck_build_is_byte_reproducible(self) -> None:
        with TemporaryDirectory() as tmp:
            first = build_deck(Path(tmp) / "a.pptx").read_bytes()
            second = build_deck(Path(tmp) / "b.pptx").read_bytes()
        self.assertEqual(first, second)

    def test_cli_scores_a_deck(self) -> None:
        with TemporaryDirectory() as tmp:
            deck = build_deck(Path(tmp) / "case.pptx")
            completed = subprocess.run(
                [sys.executable, str(RESOURCES / "gold_set_score.py"),
                 "--gold", str(PPTX_GOLD_DIR / "expected.json"), "--pptx", str(deck)],
                capture_output=True, text=True, check=True)
        result = json.loads(completed.stdout)
        self.assertEqual(result["matched"], 6)
        self.assertNotIn(tmp, completed.stdout)


class MsgGoldCaseTest(unittest.TestCase):
    def test_synthetic_case_scores_extensionless_routing_loss(self) -> None:
        gold = json.loads((MSG_GOLD_DIR / "expected.json").read_text(encoding="utf-8"))
        with TemporaryDirectory() as tmp:
            message = build_message(Path(tmp) / "case.msg")
            result = score_msg_case(gold, message)
        # Twenty-six items are expected over six attachments, one of them inside
        # the embedded message. The attachment named "scan" has no extension; a
        # reader routes it to the pdf lane by its MIME type, the lane routes by
        # extension only and reports not established, so recall is 25/26 and
        # every value the lane does state is correct. The by-reference
        # attachment's size and digest are not in the message; the lane abstains
        # on them and the gold case holds no value for them.
        self.assertEqual(result["expected_count"], 26)
        self.assertEqual(result["matched"], 25)
        self.assertEqual(result["precision"], 1.0)
        self.assertAlmostEqual(result["recall"], 25 / 26)
        self.assertEqual(result["abstained"], [["4", "size"], ["4", "sha256"], ["5", "next_lane"]])
        self.assertEqual(result["wrong_value"], [])
        self.assertEqual(result["extra"], [])
        self.assertEqual(result["missing"], [])
        self.assertEqual(result["case_id"], "msg-attachment-synthetic-01")
        self.assertEqual(len(result["message_sha256"]), 64)

    def test_lane_mismatch_is_refused(self) -> None:
        gold = json.loads((PPTX_GOLD_DIR / "expected.json").read_text(encoding="utf-8"))
        with TemporaryDirectory() as tmp:
            message = build_message(Path(tmp) / "case.msg")
            with self.assertRaises(ValueError):
                score_msg_case(gold, message)

    def test_items_key_nested_attachments_by_position_path(self) -> None:
        capture = {"attachments": [
            {"name": "Fwd", "method": "embedded-message", "next_lane": "msg", "size": None, "sha256": None,
             "attachments": [{"name": "a.pdf", "method": "by-value", "next_lane": "pdf", "size": 3,
                              "sha256": "ab"}]}]}
        self.assertEqual(msg_items(capture), [
            {"attachment": "1", "field": "name", "value": "Fwd"},
            {"attachment": "1", "field": "method", "value": "embedded-message"},
            {"attachment": "1", "field": "next_lane", "value": "msg"},
            {"attachment": "1.1", "field": "name", "value": "a.pdf"},
            {"attachment": "1.1", "field": "method", "value": "by-value"},
            {"attachment": "1.1", "field": "next_lane", "value": "pdf"},
            {"attachment": "1.1", "field": "size", "value": "3"},
            {"attachment": "1.1", "field": "sha256", "value": "ab"},
        ])

    def test_not_established_text_is_an_abstention(self) -> None:
        capture = {"attachments": [{"name": None, "method": "not established", "next_lane": "not established",
                                    "size": None, "sha256": None}]}
        values = {entry["field"]: entry["value"] for entry in msg_items(capture)}
        self.assertEqual(values, {"name": None, "method": None, "next_lane": None, "size": None, "sha256": None})

    def test_message_build_is_byte_reproducible(self) -> None:
        with TemporaryDirectory() as tmp:
            first = build_message(Path(tmp) / "a.msg").read_bytes()
            second = build_message(Path(tmp) / "b.msg").read_bytes()
        self.assertEqual(first, second)

    def test_cli_scores_a_message(self) -> None:
        with TemporaryDirectory() as tmp:
            message = build_message(Path(tmp) / "case.msg")
            completed = subprocess.run(
                [sys.executable, str(RESOURCES / "gold_set_score.py"),
                 "--gold", str(MSG_GOLD_DIR / "expected.json"), "--msg", str(message)],
                capture_output=True, text=True, check=True)
        result = json.loads(completed.stdout)
        self.assertEqual(result["matched"], 25)
        self.assertNotIn(tmp, completed.stdout)


if __name__ == "__main__":
    unittest.main()
