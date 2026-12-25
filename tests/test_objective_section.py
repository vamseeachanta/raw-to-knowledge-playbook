"""The repository Objective section (issue #89) stays in AGENTS.md and README.md word for word."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OBJECTIVE = """## Objective

The public method for turning raw archives into knowledge; it shows how we work.

- Serves: Reach
- Measure: Archives turned into knowledge by the method.
- Ecosystem objective: watch real-world work, help with the Deckhand MCP, reach people, do the work, offer paid support, and improve every cycle.
- Seamless rule: each repository states what it hands to the next layer and one measure. Work that moves neither this repository's measure nor an ecosystem objective's measure waits.
"""


class ObjectiveSectionTest(unittest.TestCase):
    def test_objective_section_near_top(self):
        for name in ("AGENTS.md", "README.md"):
            with self.subTest(file=name):
                text = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn(OBJECTIVE, text)
                # Near the top: the first H2 heading of the file.
                headings = [i for i, line in enumerate(text.splitlines()) if line.startswith("## ")]
                self.assertEqual(text.splitlines()[headings[0]], "## Objective")


if __name__ == "__main__":
    unittest.main()
