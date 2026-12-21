"""Check PR selection and coverage of the named suites on main."""
from pathlib import Path
import unittest

import yaml

from scripts.pr_tests import targets


def suite_ids(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from suite_ids(item)
        else:
            yield item.id().removeprefix("tests.")


class PullRequestTests(unittest.TestCase):
    def test_docs_keep_safety_checks(self):
        self.assertEqual(set(targets(["docs/01-document-taxonomy.md"])), {
            "tests.test_public_surface_safety_scan",
            "tests.test_identifier_gate_retirement",
            "tests.test_pr_tests",
        })

    def test_changed_validator_includes_related_suites_and_edited_tests(self):
        selected = targets([
            "README.md", "scripts/validate_ace_manifest_freshness.py",
            "tests/test_validate_ace_wave0_schema_contract.py",
        ])
        for suffix in ("manifest_freshness", "manifest_freshness_runtime",
                       "manifest_freshness_security", "manifest_evidence_integration",
                       "wave0_schema_contract"):
            self.assertIn("tests.test_validate_ace_" + suffix, selected)
        self.assertIn("tests.test_public_surface_safety_scan", selected)

    def test_unknown_shared_or_deleted_paths_run_discovery(self):
        for paths in ([], [""], ["scripts/pr_tests.py"], ["tests/fixtures/file.md"],
                      ["README.md", "tests/test_deleted.py"], ["scripts/validate_new.py"]):
            with self.subTest(paths=paths):
                self.assertEqual(targets(paths), ["discover", "-s", "tests"])

    def test_main_covers_every_discovered_test(self):
        workflow = yaml.safe_load(Path(".github/workflows/validate.yml").read_text())
        steps = workflow["jobs"]["skills-and-example"]["steps"]
        names = []
        prefix = "uv run python -m unittest "
        for step in steps:
            if step.get("if", "github.event_name == 'push'") == "github.event_name == 'push'":
                for line in step.get("run", "").splitlines():
                    if line.startswith(prefix):
                        names.extend(line.removeprefix(prefix).split())
        main = unittest.TestLoader().loadTestsFromNames(names)
        nightly = unittest.TestLoader().discover("tests")
        self.assertEqual(set(suite_ids(main)), set(suite_ids(nightly)))
