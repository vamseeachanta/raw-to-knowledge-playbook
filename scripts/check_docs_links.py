"""Check that relative links in docs/ and the mkdocs.yml navigation point at pages inside docs/.

The site is built with `mkdocs build --strict`, which stops on these errors, but only after a merge.
This check finds them in the pull request. Standard library only.
"""
import re
import sys
from pathlib import Path

LINK = re.compile(r"\]\(([^)\s]+)\)")
CODE = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)
NAV_PAGE = re.compile(r":\s+(\S+\.md)\s*$", re.MULTILINE)


def find_errors(root: Path) -> list[str]:
    docs = (root / "docs").resolve()
    errors = []
    for page in sorted(docs.rglob("*.md")):
        text = CODE.sub("", page.read_text(encoding="utf-8"))
        for link in LINK.findall(text):
            target = link.partition("#")[0]
            if not target or re.match(r"[a-z][a-z0-9+.-]*:", link, re.IGNORECASE):
                continue
            path = (page.parent / target).resolve()
            if not path.exists():
                errors.append(f"{page.relative_to(docs)}: no such file: {link}")
            elif docs not in path.parents:
                errors.append(f"{page.relative_to(docs)}: outside docs/, use a full URL: {link}")
    for target in NAV_PAGE.findall((root / "mkdocs.yml").read_text(encoding="utf-8")):
        if not (docs / target).is_file():
            errors.append(f"mkdocs.yml: no such page: {target}")
    return errors


def main() -> int:
    errors = find_errors(Path(__file__).resolve().parents[1])
    for error in errors:
        print(f"FAIL {error}")
    print(f"{'FAIL' if errors else 'PASS'}: {len(errors)} broken link(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
