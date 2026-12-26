"""Rate each office-conversion lane on four dimensions from rerunnable evidence (issue #33).

Why this exists
---------------
"We extracted it" is not "we can rely on it". This rubric states, per format
lane (xlsx, pptx, msg, docx, pdf), what the repository can show today and what
it cannot, so that a lane is trusted only as far as its evidence goes. Every
number is recomputed on each run from the gold cases under ``../gold/``; none is
typed into this file.

Dimensions and evidence
-----------------------
- **fidelity**: value precision on the lane's gold cases (matched over values
  the lane stated), from ``gold_set_score``. A wrong value counts against it;
  an abstention does not.
- **completeness**: value recall on the gold cases (matched over expected
  values), with the lane's own ``KNOWN_LOSS`` list. The lane must name what it
  does not capture.
- **verification**: the lane has a unit-test module under ``tests/`` and at
  least one gold case scored by the gold-set scorer.
- **reproducibility**: the gold source is built twice and gives the same bytes
  (sha256), and the lane run twice on it gives the same capture.

Levels (the same for each dimension)
------------------------------------
- ``0``: no evidence, or the check failed. The value is ``not established``.
- ``1``: the check passes on synthetic gold cases only. This shows the lane does
  what its construction cases test; it does not show how it behaves on real
  office files, whose producers, fonts and structures the synthetic cases do
  not sample.
- ``2``: the check also passes on at least one gold case drawn from a cleared
  real document. No such case exists yet, so no lane reaches level 2.

A gold case is synthetic when the ``source`` field of its ``expected.json``
starts with ``synthetic``; any other case counts as cleared real. A lane is
``trusted_for_real_documents`` only at level 2 on all four dimensions.

Reproducibility at level 1 is two runs in one environment; it does not
establish byte-identical output across Python versions or platforms.

Usage
-----
``python3 lane_maturity.py`` prints the report as JSON; ``--markdown`` prints
the table. Standard library only. The output names sources by sha256, never by
host path.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Callable

RESOURCES = Path(__file__).resolve().parent
GOLD_ROOT = RESOURCES.parent / "gold"
REPO_ROOT = RESOURCES.parents[2]
sys.path.insert(0, str(RESOURCES))

import gold_set_score  # noqa: E402

__all__ = ["DIMENSIONS", "LANES", "LaneSpec", "assess_all", "assess_lane", "rate", "to_markdown"]

DIMENSIONS = ("fidelity", "completeness", "verification", "reproducibility")
NOT_ESTABLISHED = "not established"


@dataclass(frozen=True)
class LaneSpec:
    """Where a lane's code, tests and gold cases live."""

    lane: str
    module: str
    capture: str
    scorer: str
    unit_tests: str
    gold_prefix: str
    builder_module: str
    builder: str
    suffix: str


LANES = (
    LaneSpec("xlsx-formula-chart", "xlsx_formula_capture", "capture_xlsx", "score_xlsx_formula_case",
             "test_xlsx_formula_capture", "xlsx-", "build_workbook", "build_workbook", ".xlsx"),
    LaneSpec("pptx-diagram-chart-notes", "pptx_diagram_capture", "capture_pptx", "score_pptx_case",
             "test_pptx_diagram_capture", "pptx-", "build_deck", "build_deck", ".pptx"),
    LaneSpec("msg-attachment-harvest", "msg_attachment_harvest", "harvest_msg", "score_msg_case",
             "test_msg_attachment_harvest", "msg-", "build_message", "build_message", ".msg"),
    LaneSpec("docx-text-tables", "docx_text_capture", "capture_docx", "score_docx_case",
             "test_docx_text_capture", "docx-", "build_document", "build_document", ".docx"),
    LaneSpec("pdf-text-layer", "pdf_text_capture", "capture_pdf", "score_pdf_case",
             "test_pdf_text_capture", "pdf-", "build_pdf", "build_pdf", ".pdf"),
)


def rate(evidence: bool, synthetic: int, cleared_real: int) -> int:
    """Level of one dimension: 0 without passing evidence, 1 synthetic only, 2 with a real case."""
    if not evidence or synthetic + cleared_real == 0:
        return 0
    return 2 if cleared_real > 0 else 1


def gold_dirs_for(spec: LaneSpec) -> list[Path]:
    """Gold-case folders of a lane, by folder-name prefix, in name order."""
    return sorted(p for p in GOLD_ROOT.iterdir() if p.is_dir() and p.name.startswith(spec.gold_prefix))


def assess_lane(spec: LaneSpec, gold_dirs: list[Path] | None = None) -> dict[str, Any]:
    """Rate one lane on the four dimensions from its gold cases, known loss and tests."""
    dirs = gold_dirs_for(spec) if gold_dirs is None else gold_dirs
    lane_module = importlib.import_module(spec.module)
    if lane_module.LANE != spec.lane:
        raise ValueError(f"{spec.module}.LANE is {lane_module.LANE!r}, not {spec.lane!r}")
    capture = getattr(lane_module, spec.capture)
    scorer: Callable[[dict[str, Any], Path], dict[str, Any]] = getattr(gold_set_score, spec.scorer)

    cases: list[dict[str, Any]] = []
    for folder in dirs:
        cases.append(_run_case(spec, folder, capture, scorer))
    synthetic = sum(1 for case in cases if case["synthetic"])
    real = len(cases) - synthetic

    matched = sum(case["matched"] for case in cases)
    expected = sum(case["expected"] for case in cases)
    stated = sum(case["stated"] for case in cases)
    precision = matched / stated if stated else None
    recall = matched / expected if expected else None
    known_loss = list(lane_module.KNOWN_LOSS)
    tests_exist = (REPO_ROOT / "tests" / f"{spec.unit_tests}.py").is_file()
    same_bytes = bool(cases) and all(case["source_bytes_identical"] for case in cases)
    same_capture = bool(cases) and all(case["capture_identical"] for case in cases)

    fidelity = {
        "precision": precision,
        "level": rate(precision is not None, synthetic, real),
        "note": _note(precision, "no gold case states a value for this lane"),
    }
    completeness = {
        "recall": recall,
        "matched": matched,
        "expected": expected,
        "known_loss": known_loss,
        "level": rate(recall is not None and bool(known_loss), synthetic, real),
        "note": _note(recall, "no gold case holds an expected value for this lane"),
    }
    verification = {
        "unit_tests": spec.unit_tests,
        "unit_tests_present": tests_exist,
        "gold_cases_scored": len(cases),
        "level": rate(tests_exist and bool(cases), synthetic, real),
    }
    reproducibility = {
        "source_bytes_identical": same_bytes,
        "capture_identical": same_capture,
        "level": rate(same_bytes and same_capture, synthetic, real),
        "scope": "two runs in one environment; across versions and platforms not established",
    }
    levels = [fidelity["level"], completeness["level"], verification["level"], reproducibility["level"]]
    trusted = min(levels) >= 2
    if trusted:
        basis = "level 2 on all four dimensions"
    elif real == 0:
        basis = f"{NOT_ESTABLISHED}: no gold case from a cleared real document"
    else:
        basis = f"{NOT_ESTABLISHED}: a dimension is below level 2"
    return {
        "lane": spec.lane,
        "gold_cases": {"synthetic": synthetic, "cleared_real": real,
                       "ids": [case["case_id"] for case in cases]},
        "fidelity": fidelity,
        "completeness": completeness,
        "verification": verification,
        "reproducibility": reproducibility,
        "trusted_for_real_documents": trusted,
        "trust_basis": basis,
        "cases": cases,
    }


def assess_all() -> dict[str, Any]:
    """Rate every office lane, in the order of ``LANES``."""
    return {
        "rubric": "per-lane maturity, issue #33",
        "levels": {"0": NOT_ESTABLISHED, "1": "synthetic gold cases only",
                   "2": "also at least one cleared real-document case"},
        "lanes": [assess_lane(spec) for spec in LANES],
    }


def to_markdown(report: dict[str, Any]) -> str:
    """The rubric as a Markdown table, one row per lane."""
    lines = [
        "| Lane | Gold cases (synthetic / real) | Precision | Recall | Fidelity | Completeness "
        "| Verification | Reproducibility | Trusted for real documents |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in report["lanes"]:
        comp = row["completeness"]
        lines.append(
            f"| {row['lane']} | {row['gold_cases']['synthetic']} / {row['gold_cases']['cleared_real']} "
            f"| {_fmt(row['fidelity']['precision'])} | {_fmt(comp['recall'])} ({comp['matched']} of {comp['expected']}) "
            f"| {row['fidelity']['level']} | {comp['level']} | {row['verification']['level']} "
            f"| {row['reproducibility']['level']} | {'yes' if row['trusted_for_real_documents'] else 'no'} |"
        )
    return "\n".join(lines) + "\n"


def _load_builder(spec: LaneSpec, folder: Path) -> Any:
    """Load the builder module from this case's own folder.

    ``importlib.import_module`` caches a module by name, so a second gold case of
    the same lane would be built by the first case's file. The file is loaded
    under a name unique to the folder and is not left in ``sys.modules``.
    """
    path = folder / f"{spec.builder_module}.py"
    name = f"_gold_builder_{hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:16]}"
    module_spec = importlib.util.spec_from_file_location(name, path)
    if module_spec is None or module_spec.loader is None:
        raise ImportError(f"cannot load {spec.builder_module}.py from gold case {folder.name}")
    module = importlib.util.module_from_spec(module_spec)
    sys.modules[name] = module
    sys.path.insert(0, str(folder))
    try:
        module_spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(folder))
        sys.modules.pop(name, None)
    return module


def _run_case(spec: LaneSpec, folder: Path, capture: Callable[..., dict[str, Any]],
              scorer: Callable[[dict[str, Any], Path], dict[str, Any]]) -> dict[str, Any]:
    gold = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    build = getattr(_load_builder(spec, folder), spec.builder)
    with TemporaryDirectory() as first, TemporaryDirectory() as second:
        name = f"{gold['case_id']}{spec.suffix}"
        path_a = build(Path(first) / name)
        path_b = build(Path(second) / name)
        digest_a = hashlib.sha256(Path(path_a).read_bytes()).hexdigest()
        digest_b = hashlib.sha256(Path(path_b).read_bytes()).hexdigest()
        capture_a = json.dumps(capture(path_a), sort_keys=True)
        capture_b = json.dumps(capture(path_b), sort_keys=True)
        score = scorer(gold, path_a)
    stated = score["matched"] + len(score["wrong_value"]) + len(score["extra"])
    return {
        "case_id": gold["case_id"],
        "synthetic": str(gold.get("source", "")).startswith("synthetic"),
        "case_file_sha256": digest_a,
        "source_bytes_identical": digest_a == digest_b,
        "capture_identical": capture_a == capture_b,
        "matched": score["matched"],
        "expected": score["expected_count"],
        "stated": stated,
        "abstained": len(score["abstained"]),
        "wrong_value": len(score["wrong_value"]),
        "missing": len(score["missing"]),
    }


def _note(value: float | None, reason: str) -> str:
    return "measured" if value is not None else f"{NOT_ESTABLISHED}: {reason}"


def _fmt(value: float | None) -> str:
    return NOT_ESTABLISHED if value is None else f"{value:.3f}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--markdown", action="store_true", help="print the Markdown table, not JSON")
    args = parser.parse_args(argv)
    report = assess_all()
    if args.markdown:
        sys.stdout.write(to_markdown(report))
    else:
        json.dump(report, sys.stdout, indent=2)
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
