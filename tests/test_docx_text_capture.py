"""Tests for the dependency-free docx text and table lane (issue #33).

Fixtures are synthetic documents written here as OOXML zip parts, so the test
needs no third-party reader and no corpus file. The expected paragraphs and
cells are the literal contents of those parts.
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

REPO_ROOT = Path(__file__).resolve().parents[1]
RESOURCE = REPO_ROOT / "skills" / "format-coverage-ledger" / "resources" / "docx_text_capture.py"
sys.path.insert(0, str(RESOURCE.parent))

from docx_text_capture import KNOWN_LOSS, LANE, capture_docx  # noqa: E402

HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
ROOT_RELS = (
    HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
    'relationships/officeDocument" Target="{target}"/></Relationships>'
)


def write_docx(folder: Path, body: str, target: str = "word/document.xml", name: str = "case.docx") -> Path:
    path = folder / name
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", HEAD + "<Types/>")
        archive.writestr("_rels/.rels", ROOT_RELS.format(target=target))
        archive.writestr(target.lstrip("/"), HEAD + f"<w:document {W}><w:body>{body}</w:body></w:document>")
    return path


def run(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


class ParagraphTest(unittest.TestCase):
    def capture(self, body: str) -> dict:
        with TemporaryDirectory() as tmp:
            return capture_docx(write_docx(Path(tmp), body))

    def test_runs_joined_with_style(self) -> None:
        result = self.capture(f'<w:p><w:pPr><w:pStyle w:val="Title"/></w:pPr>{run("A ")}{run("b")}</w:p>')
        self.assertEqual(result["paragraphs"], [{"index": 1, "style": "Title", "text": "A b"}])

    def test_tab_and_break(self) -> None:
        result = self.capture("<w:p><w:r><w:t>x</w:t><w:tab/><w:t>y</w:t><w:br/><w:t>z</w:t></w:r></w:p>")
        self.assertEqual(result["paragraphs"][0]["text"], "x\ty\nz")

    def test_tracked_change_read_as_accepted(self) -> None:
        body = (f'<w:p>{run("v")}<w:del w:id="1"><w:r><w:delText>1</w:delText></w:r></w:del>'
                f'<w:ins w:id="2">{run("2")}</w:ins></w:p>')
        result = self.capture(body)
        self.assertEqual(result["paragraphs"][0]["text"], "v2")
        self.assertEqual(result["counts"]["insertions"], 1)
        self.assertEqual(result["counts"]["deletions"], 1)

    def test_hyperlink_text_kept_field_code_dropped(self) -> None:
        body = (f'<w:p><w:hyperlink w:anchor="x">{run("link")}</w:hyperlink>'
                '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> PAGE </w:instrText></w:r>'
                f'<w:r><w:fldChar w:fldCharType="separate"/></w:r>{run("3")}'
                '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
        self.assertEqual(self.capture(body)["paragraphs"][0]["text"], "link3")

    def test_text_box_not_read_into_paragraph(self) -> None:
        body = (f'<w:p>{run("before")}<w:r><w:drawing><w:txbxContent><w:p>{run("boxed")}</w:p>'
                "</w:txbxContent></w:drawing></w:r></w:p>")
        result = self.capture(body)
        self.assertEqual([p["text"] for p in result["paragraphs"]], ["before"])
        self.assertEqual(result["counts"]["drawings"], 1)

    def test_block_content_control_descended(self) -> None:
        body = f'<w:sdt><w:sdtContent><w:p>{run("inside")}</w:p></w:sdtContent></w:sdt><w:p>{run("after")}</w:p>'
        self.assertEqual([p["text"] for p in self.capture(body)["paragraphs"]], ["inside", "after"])

    def test_empty_paragraph_counted(self) -> None:
        result = self.capture(f"<w:p/><w:p>{run('x')}</w:p>")
        self.assertEqual(result["paragraphs"], [{"index": 1, "style": None, "text": ""},
                                                {"index": 2, "style": None, "text": "x"}])


class TableTest(unittest.TestCase):
    def test_grid_span_and_vertical_merge(self) -> None:
        body = (
            "<w:tbl><w:tr>"
            f'<w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr><w:p>{run("wide")}</w:p></w:tc>'
            f'<w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr><w:p>{run("top")}</w:p></w:tc>'
            "</w:tr><w:tr>"
            f"<w:tc><w:p>{run('a')}</w:p><w:p>{run('b')}</w:p></w:tc><w:tc><w:p/></w:tc>"
            '<w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc>'
            "</w:tr></w:tbl>"
        )
        with TemporaryDirectory() as tmp:
            result = capture_docx(write_docx(Path(tmp), body))
        rows = result["tables"][0]["rows"]
        self.assertEqual(rows[0], [
            {"grid_column": 1, "grid_span": 2, "text": "wide", "merge": None},
            {"grid_column": 3, "grid_span": 1, "text": "top", "merge": "restart"},
        ])
        self.assertEqual(rows[1], [
            {"grid_column": 1, "grid_span": 1, "text": "a\nb", "merge": None},
            {"grid_column": 2, "grid_span": 1, "text": "", "merge": None},
            {"grid_column": 3, "grid_span": 1, "text": "top", "merge": "continue", "merge_origin_row": 1},
        ])
        self.assertEqual(result["paragraphs"], [])  # cell paragraphs are not body paragraphs

    def test_merge_chain_reads_the_restart_cell_text(self) -> None:
        # Rows 2 and 3 both continue the merge restarted in row 1; the text in
        # a continuation cell's own paragraph is not the merged cell's text.
        body = (
            "<w:tbl>"
            f'<w:tr><w:tc><w:p>{run("a")}</w:p></w:tc><w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr><w:p>{run("top")}</w:p></w:tc></w:tr>'
            f'<w:tr><w:tc><w:p>{run("b")}</w:p></w:tc><w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p>{run("stray")}</w:p></w:tc></w:tr>'
            f'<w:tr><w:tc><w:p>{run("c")}</w:p></w:tc><w:tc><w:tcPr><w:vMerge w:val="continue"/></w:tcPr><w:p/></w:tc></w:tr>'
            "</w:tbl>"
        )
        with TemporaryDirectory() as tmp:
            result = capture_docx(write_docx(Path(tmp), body))
        rows = result["tables"][0]["rows"]
        self.assertEqual([row[1]["text"] for row in rows], ["top", "top", "top"])
        self.assertEqual([row[1].get("merge_origin_row") for row in rows], [None, 1, 1])

    def test_continuation_without_restart_above_is_not_established(self) -> None:
        # The cell above has no vMerge, and a first-row continuation has no
        # cell above at all: no merge group is started, so no text is stated.
        body = (
            "<w:tbl>"
            f'<w:tr><w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p>{run("x")}</w:p></w:tc><w:tc><w:p>{run("plain")}</w:p></w:tc></w:tr>'
            f'<w:tr><w:tc><w:p>{run("y")}</w:p></w:tc><w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc></w:tr>'
            "</w:tbl>"
        )
        with TemporaryDirectory() as tmp:
            result = capture_docx(write_docx(Path(tmp), body))
        rows = result["tables"][0]["rows"]
        self.assertIsNone(rows[0][0]["text"])
        self.assertIsNone(rows[0][0]["merge_origin_row"])
        self.assertIsNone(rows[1][1]["text"])
        self.assertIsNone(rows[1][1]["merge_origin_row"])

    def test_continuation_with_a_different_span_is_not_established(self) -> None:
        body = (
            "<w:tbl>"
            f'<w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/><w:vMerge w:val="restart"/></w:tcPr><w:p>{run("wide")}</w:p></w:tc></w:tr>'
            f'<w:tr><w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc><w:tc><w:p>{run("z")}</w:p></w:tc></w:tr>'
            "</w:tbl>"
        )
        with TemporaryDirectory() as tmp:
            result = capture_docx(write_docx(Path(tmp), body))
        cell = result["tables"][0]["rows"][1][0]
        self.assertIsNone(cell["text"])
        self.assertIsNone(cell["merge_origin_row"])

    def test_grid_before_offsets_first_cell(self) -> None:
        body = (
            '<w:tbl><w:tr><w:trPr><w:gridBefore w:val="1"/></w:trPr>'
            f"<w:tc><w:p>{run('b')}</w:p></w:tc><w:tc><w:p>{run('c')}</w:p></w:tc></w:tr></w:tbl>"
        )
        with TemporaryDirectory() as tmp:
            result = capture_docx(write_docx(Path(tmp), body))
        self.assertEqual([cell["grid_column"] for cell in result["tables"][0]["rows"][0]], [2, 3])

    def test_nested_table_counted_not_read(self) -> None:
        body = f"<w:tbl><w:tr><w:tc><w:tbl><w:tr><w:tc><w:p>{run('deep')}</w:p></w:tc></w:tr></w:tbl><w:p/></w:tc></w:tr></w:tbl>"
        with TemporaryDirectory() as tmp:
            result = capture_docx(write_docx(Path(tmp), body))
        self.assertEqual(result["tables"][0]["rows"][0][0]["text"], "")
        self.assertEqual(result["tables"][0]["nested_tables"], 1)


class PackageTest(unittest.TestCase):
    def test_main_part_found_through_relationship(self) -> None:
        with TemporaryDirectory() as tmp:
            result = capture_docx(write_docx(Path(tmp), f"<w:p>{run('x')}</w:p>", target="/word/main.xml"))
        self.assertEqual(result["main_part"], "word/main.xml")
        self.assertEqual(result["paragraphs"][0]["text"], "x")

    def test_not_a_zip_refused(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.docx"
            path.write_bytes(b"not a zip")
            with self.assertRaises(ValueError):
                capture_docx(path)

    def test_presentation_refused(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "deck.docx"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("ppt/presentation.xml", HEAD + "<p/>")
            with self.assertRaisesRegex(ValueError, "document part"):
                capture_docx(path)

    def test_coverage_declared_and_no_host_path(self) -> None:
        with TemporaryDirectory() as tmp:
            path = write_docx(Path(tmp), f"<w:p>{run('x')}</w:p>")
            completed = subprocess.run([sys.executable, str(RESOURCE), str(path), "--corpus-root", tmp],
                                       check=True, capture_output=True, text=True)
        result = json.loads(completed.stdout)
        self.assertEqual(result["coverage"]["lane"], LANE)
        self.assertEqual(result["coverage"]["known_loss"], list(KNOWN_LOSS))
        self.assertEqual(result["source"]["corpus_relative_path"], "case.docx")
        self.assertNotIn(tmp, completed.stdout)


if __name__ == "__main__":
    unittest.main()
