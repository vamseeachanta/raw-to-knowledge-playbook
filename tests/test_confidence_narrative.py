"""The office-lane confidence narrative stays in step with the gold-set evidence (issue #33).

The narrative quotes, per lane, the matched and expected counts of the committed
regression baseline. If a lane's baseline moves, this test fails until the page
is updated, so the page never states a score the corpus no longer gives.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "case-studies" / "office-lane-confidence-narrative.md"
BASELINE = ROOT / "skills" / "format-coverage-ledger" / "gold" / "regression-baseline.json"
MKDOCS = ROOT / "mkdocs.yml"


class ConfidenceNarrativeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.assertTrue(PAGE.is_file(), f"missing {PAGE.relative_to(ROOT)}")
        self.text = PAGE.read_text(encoding="utf-8")

    def test_every_baseline_case_is_quoted_with_its_counts(self) -> None:
        cases = json.loads(BASELINE.read_text(encoding="utf-8"))["cases"]
        for case in cases:
            row = next((line for line in self.text.splitlines()
                        if line.startswith("|") and f"`{case['lane']}`" in line), None)
            self.assertIsNotNone(row, f"no table row for lane {case['lane']}")
            self.assertIn(f"{case['matched']} of {case['expected']}", row, case["lane"])
            self.assertIn(f"`{case['case_id']}`", row, case["lane"])

    def test_no_table_row_names_a_lane_outside_the_baseline(self) -> None:
        lanes = {c["lane"] for c in json.loads(BASELINE.read_text(encoding="utf-8"))["cases"]}
        quoted = set(re.findall(r"^\| `([a-z0-9-]+)` \|", self.text, flags=re.MULTILINE))
        self.assertEqual(quoted, lanes)

    def test_private_measurements_are_marked_not_reproducible_here(self) -> None:
        self.assertIn("not reproducible from this repository", self.text)

    def test_page_is_in_the_site_navigation(self) -> None:
        self.assertIn("case-studies/office-lane-confidence-narrative.md",
                      MKDOCS.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
