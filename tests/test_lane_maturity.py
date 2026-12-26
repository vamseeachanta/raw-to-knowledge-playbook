"""Tests for the per-lane maturity rubric of the confidence programme (issue #33).

The rubric rates each office-conversion lane on fidelity, completeness,
verification and reproducibility from evidence the repository can rerun: the
gold cases, the lane's own known-loss list and its unit-test module. The
expected scores below are the ones the gold-set scorer already pins in
``tests.test_gold_set_score``; this suite checks that the rubric reports them
and that it does not rate a lane above its evidence.
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RESOURCES = REPO_ROOT / "skills" / "format-coverage-ledger" / "resources"
sys.path.insert(0, str(RESOURCES))

from lane_maturity import LANES, assess_lane, assess_all, rate  # noqa: E402

# lane: (matched, expected) on its synthetic gold case, as pinned by the scorer tests.
PINNED = {
    "xlsx-formula-chart": (5, 7),
    "pptx-diagram-chart-notes": (6, 7),
    "msg-attachment-harvest": (26, 26),
    "docx-text-tables": (16, 16),
    "pdf-text-layer": (6, 7),
}


class LaneMaturityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.report = assess_all()
        cls.by_lane = {row["lane"]: row for row in cls.report["lanes"]}

    def test_every_office_lane_is_rated(self) -> None:
        self.assertEqual(set(self.by_lane), set(PINNED))
        self.assertEqual([spec.lane for spec in LANES], [row["lane"] for row in self.report["lanes"]])

    def test_gold_scores_match_the_pinned_scorer_results(self) -> None:
        for lane, (matched, expected) in PINNED.items():
            with self.subTest(lane=lane):
                fidelity = self.by_lane[lane]["fidelity"]
                completeness = self.by_lane[lane]["completeness"]
                self.assertEqual(fidelity["precision"], 1.0)
                self.assertEqual(completeness["matched"], matched)
                self.assertEqual(completeness["expected"], expected)
                self.assertAlmostEqual(completeness["recall"], matched / expected)

    def test_synthetic_evidence_never_rates_above_level_one(self) -> None:
        for lane, row in self.by_lane.items():
            with self.subTest(lane=lane):
                self.assertEqual(row["gold_cases"]["synthetic"], 1)
                self.assertEqual(row["gold_cases"]["cleared_real"], 0)
                for dimension in ("fidelity", "completeness", "verification", "reproducibility"):
                    self.assertLessEqual(row[dimension]["level"], 1, dimension)
                self.assertFalse(row["trusted_for_real_documents"])
                self.assertIn("not established", row["trust_basis"])

    def test_reproducibility_is_measured_by_rebuilding_and_rerunning(self) -> None:
        for lane, row in self.by_lane.items():
            with self.subTest(lane=lane):
                evidence = row["reproducibility"]
                self.assertTrue(evidence["source_bytes_identical"])
                self.assertTrue(evidence["capture_identical"])
                self.assertEqual(evidence["level"], 1)

    def test_completeness_names_the_known_loss(self) -> None:
        for lane, row in self.by_lane.items():
            with self.subTest(lane=lane):
                self.assertGreater(len(row["completeness"]["known_loss"]), 0)

    def test_verification_points_at_an_existing_test_module(self) -> None:
        for lane, row in self.by_lane.items():
            with self.subTest(lane=lane):
                module = row["verification"]["unit_tests"]
                self.assertTrue((REPO_ROOT / "tests" / f"{module}.py").is_file(), module)
                self.assertEqual(row["verification"]["level"], 1)

    def test_rate_needs_a_real_case_for_level_two(self) -> None:
        self.assertEqual(rate(evidence=False, synthetic=1, cleared_real=0), 0)
        self.assertEqual(rate(evidence=True, synthetic=0, cleared_real=0), 0)
        self.assertEqual(rate(evidence=True, synthetic=1, cleared_real=0), 1)
        self.assertEqual(rate(evidence=True, synthetic=1, cleared_real=1), 2)

    def test_a_lane_without_a_gold_case_is_not_established(self) -> None:
        spec = LANES[0]
        row = assess_lane(spec, gold_dirs=[])
        self.assertIsNone(row["fidelity"]["precision"])
        self.assertIsNone(row["completeness"]["recall"])
        self.assertEqual(row["fidelity"]["level"], 0)
        self.assertEqual(row["completeness"]["level"], 0)
        self.assertEqual(row["reproducibility"]["level"], 0)
        self.assertIn("not established", row["fidelity"]["note"])

    def test_cli_prints_json_without_host_paths(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(RESOURCES / "lane_maturity.py")],
            check=True, capture_output=True, text=True,
        )
        report = json.loads(completed.stdout)
        self.assertEqual(len(report["lanes"]), len(PINNED))
        self.assertNotIn(str(REPO_ROOT), completed.stdout)
        self.assertNotIn("/tmp", completed.stdout)


if __name__ == "__main__":
    unittest.main()


class SecondGoldCaseTest(unittest.TestCase):
    """Two gold cases of one lane must each be built by the builder in their own folder."""

    def test_each_case_is_built_by_its_own_builder(self) -> None:
        import hashlib
        import shutil
        import tempfile

        spec = next(s for s in LANES if s.lane == "pdf-text-layer")
        source = RESOURCES.parent / "gold" / "pdf-text-synthetic-01"
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp) / "pdf-a", Path(tmp) / "pdf-b"
            shutil.copytree(source, first)
            shutil.copytree(source, second)
            # The second builder appends a PDF comment after the file, so its bytes differ.
            builder = second / f"{spec.builder_module}.py"
            builder.write_text(builder.read_text(encoding="utf-8") + (
                "\n\n_first_build = build_pdf\n\n\n"
                "def build_pdf(out):\n"
                "    path = _first_build(out)\n"
                "    Path(path).write_bytes(Path(path).read_bytes() + b'% second case\\n')\n"
                "    return path\n"), encoding="utf-8")
            gold = json.loads((second / "expected.json").read_text(encoding="utf-8"))
            gold["case_id"] = "pdf-text-synthetic-02"
            (second / "expected.json").write_text(json.dumps(gold), encoding="utf-8")
            # Expected bytes of the second case: the first builder's file plus the comment.
            direct = Path(tmp) / "direct.pdf"
            subprocess.run([sys.executable, str(first / f"{spec.builder_module}.py"), str(direct)],
                           check=True, capture_output=True)
            second_sha = hashlib.sha256(direct.read_bytes() + b"% second case\n").hexdigest()

            row = assess_lane(spec, gold_dirs=[first, second])

        cases = {case["case_id"]: case for case in row["cases"]}
        self.assertEqual(set(cases), {"pdf-text-synthetic-01", "pdf-text-synthetic-02"})
        self.assertNotEqual(cases["pdf-text-synthetic-01"]["case_file_sha256"],
                            cases["pdf-text-synthetic-02"]["case_file_sha256"])
        self.assertEqual(cases["pdf-text-synthetic-02"]["case_file_sha256"], second_sha)
