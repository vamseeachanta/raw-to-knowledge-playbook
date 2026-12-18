import tempfile
import unittest
from pathlib import Path

from scripts.check_docs_links import find_errors


class DocsLinksTest(unittest.TestCase):
    def errors_for(self, page: str, nav: str = "nav:\n  - Home: index.md\n") -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs/other.md").write_text("# Other\n", encoding="utf-8")
            (root / "outside.md").write_text("# Outside\n", encoding="utf-8")
            (root / "docs/index.md").write_text(page, encoding="utf-8")
            (root / "mkdocs.yml").write_text(nav, encoding="utf-8")
            return find_errors(root)

    def test_good_links_pass(self):
        self.assertEqual(self.errors_for("[a](other.md#x) [b](https://example.com/y) [c](#top) `[d](gone.md)`"), [])

    def test_missing_file_fails(self):
        self.assertEqual(len(self.errors_for("[a](gone.md)")), 1)

    def test_link_leaving_docs_fails(self):
        self.assertIn("outside docs/", self.errors_for("[a](../outside.md)")[0])

    def test_missing_nav_page_fails(self):
        self.assertIn("mkdocs.yml", self.errors_for("ok", "nav:\n  - Gone: gone.md\n")[0])


if __name__ == "__main__":
    unittest.main()
