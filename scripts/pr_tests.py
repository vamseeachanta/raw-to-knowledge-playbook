"""Run smoke tests plus changed validators. Unmapped changes run all tests."""
from pathlib import Path
import subprocess
import sys

FULL = ["discover", "-s", "tests"]


def targets(paths):
    if not paths:
        return FULL
    selected = {"test_public_surface_safety_scan", "test_identifier_gate_retirement", "test_pr_tests"}
    for path in paths:
        p = Path(path)
        if p.suffix == ".md" and (len(p.parts) == 1 or p.parts[0] == "docs"):
            # The workflow also runs the documentation links suite on every PR.
            continue
        if not p.is_file() or not p.stem.isidentifier():
            return FULL
        if p.parent == Path("tests") and p.match("test_*.py"):
            selected.add(p.stem)
        elif p.parent == Path("scripts") and p.match("validate_*.py"):
            matches = list(Path("tests").glob(f"test_{p.stem}*.py"))
            if not matches:
                return FULL
            selected.update(t.stem for t in matches)
            if p.stem in {"validate_ace_ingested_success_metric", "validate_ace_public_artifacts"}:
                # Both ingestion validators import these modules.
                selected.update({"test_validate_ace_wave1_text_json", "test_validate_ace_wave2_spreadsheet_csv"})
            if p.stem in {"validate_ace_manifest_freshness", "validate_ace_bounded_sampling_firewall"}:
                selected.add("test_validate_ace_manifest_evidence_integration")
        else:
            return FULL
    return ["tests." + name for name in sorted(selected)]


if __name__ == "__main__":
    changed = Path(sys.argv[1]).read_bytes().decode(errors="surrogateescape")
    args = targets(changed.rstrip("\0").split("\0"))
    subprocess.run([sys.executable, "-m", "unittest", *args], check=True)
