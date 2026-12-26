"""Tests for the dependency-free xlsx formula and chart-series capture lane (issue #33).

Fixtures are synthetic workbooks written here as OOXML zip parts, so the test needs
no third-party reader and no corpus file. The expected formulas and chart references
are the literal contents of those parts.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

REPO_ROOT = Path(__file__).resolve().parents[1]
RESOURCE = REPO_ROOT / "skills" / "format-coverage-ledger" / "resources" / "xlsx_formula_capture.py"
sys.path.insert(0, str(RESOURCE.parent))

from xlsx_formula_capture import capture_xlsx  # noqa: E402

CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    "</Types>"
)

WORKBOOK = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    "<sheets>"
    '<sheet name="Rates" sheetId="1" r:id="rId1"/>'
    '<sheet name="Summary" sheetId="2" r:id="rId2"/>'
    "</sheets>"
    "<definedNames>"
    '<definedName name="design_margin">Rates!$B$2</definedName>'
    '<definedName name="rate" localSheetId="0">Rates!$B$1</definedName>'
    '<definedName name="rate" localSheetId="1">Summary!$A$1</definedName>'
    "</definedNames>"
    "</workbook>"
)

WORKBOOK_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Target="worksheets/sheet1.xml"'
    ' Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
    '<Relationship Id="rId2" Target="worksheets/sheet2.xml"'
    ' Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
    "</Relationships>"
)

SHEET1 = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
    '<row r="1"><c r="A1" t="str"><v>rate</v></c><c r="B1"><v>12.5</v></c></row>'
    '<row r="2"><c r="A2" t="str"><v>margin</v></c>'
    '<c r="B2"><f>B1*0.8</f><v>10</v></c></row>'
    '<row r="3"><c r="B3"><f t="shared" ref="B3:B4" si="0">B2*2</f><v>20</v></c></row>'
    '<row r="4"><c r="B4"><f t="shared" si="0"/><v>40</v></c></row>'
    "</sheetData></worksheet>"
)

SHEET2 = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
    '<row r="1"><c r="A1"><f>SUM(Rates!B1:B4)</f><v>82.5</v></c></row>'
    "</sheetData></worksheet>"
)

CHART2_SCATTER_BUBBLE = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
    "<c:chart><c:plotArea>"
    "<c:scatterChart><c:ser><c:idx val=\"0\"/>"
    "<c:xVal><c:numRef><c:f>Rates!$A$1:$A$4</c:f></c:numRef></c:xVal>"
    "<c:yVal><c:numRef><c:f>Rates!$B$1:$B$4</c:f></c:numRef></c:yVal>"
    "</c:ser></c:scatterChart>"
    "<c:bubbleChart><c:ser><c:idx val=\"1\"/>"
    "<c:xVal><c:numRef><c:f>Summary!$A$1</c:f></c:numRef></c:xVal>"
    "<c:yVal><c:numRef><c:f>Summary!$B$1</c:f></c:numRef></c:yVal>"
    "<c:bubbleSize><c:numRef><c:f>Summary!$C$1</c:f></c:numRef></c:bubbleSize>"
    "</c:ser></c:bubbleChart>"
    "</c:plotArea></c:chart></c:chartSpace>"
)

CHART1 = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
    "<c:chart><c:plotArea><c:lineChart>"
    "<c:ser><c:idx val=\"0\"/>"
    "<c:tx><c:strRef><c:f>Rates!$A$2</c:f></c:strRef></c:tx>"
    "<c:cat><c:numRef><c:f>Rates!$A$1:$A$4</c:f></c:numRef></c:cat>"
    "<c:val><c:numRef><c:f>Rates!$B$1:$B$4</c:f></c:numRef></c:val>"
    "</c:ser>"
    "</c:lineChart></c:plotArea></c:chart></c:chartSpace>"
)


def _write_workbook(path: Path, *, with_chart: bool = True) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr("xl/workbook.xml", WORKBOOK)
        archive.writestr("xl/_rels/workbook.xml.rels", WORKBOOK_RELS)
        archive.writestr("xl/worksheets/sheet1.xml", SHEET1)
        archive.writestr("xl/worksheets/sheet2.xml", SHEET2)
        if with_chart:
            archive.writestr("xl/charts/chart1.xml", CHART1)
            archive.writestr("xl/charts/chart2.xml", CHART2_SCATTER_BUBBLE)


class XlsxFormulaCaptureTest(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.workbook = self.root / "calc.xlsx"
        _write_workbook(self.workbook)
        self.result = capture_xlsx(self.workbook)

    def tearDown(self) -> None:
        self._temp.cleanup()

    def test_sheet_names_and_order_come_from_the_workbook_part(self):
        self.assertEqual(["Rates", "Summary"], [sheet["name"] for sheet in self.result["sheets"]])

    def test_plain_formula_is_captured_with_its_cell(self):
        rates = self.result["sheets"][0]
        self.assertIn({"cell": "B2", "formula": "B1*0.8", "kind": "normal"}, rates["formulas"])

    def test_cross_sheet_formula_is_captured(self):
        summary = self.result["sheets"][1]
        self.assertEqual(
            [{"cell": "A1", "formula": "SUM(Rates!B1:B4)", "kind": "normal"}],
            summary["formulas"],
        )

    def test_shared_formula_master_and_follower_are_distinguished(self):
        formulas = {entry["cell"]: entry for entry in self.result["sheets"][0]["formulas"]}
        self.assertEqual("shared_master", formulas["B3"]["kind"])
        self.assertEqual("B2*2", formulas["B3"]["formula"])
        self.assertEqual("shared_follower", formulas["B4"]["kind"])
        self.assertIsNone(formulas["B4"]["formula"])
        self.assertEqual("B3", formulas["B4"]["shared_master_cell"])
        self.assertEqual("not established", formulas["B4"]["note"])

    def test_cells_without_a_formula_are_not_reported(self):
        cells = {entry["cell"] for entry in self.result["sheets"][0]["formulas"]}
        self.assertNotIn("A1", cells)
        self.assertNotIn("B1", cells)

    def test_formula_count_is_per_sheet_and_total(self):
        self.assertEqual([3, 1], [sheet["formula_count"] for sheet in self.result["sheets"]])
        self.assertEqual(4, self.result["formula_count"])

    def test_defined_names_are_captured_with_their_scope(self):
        self.assertIn(
            {"name": "design_margin", "reference": "Rates!$B$2", "scope": "workbook",
             "local_sheet_id": None, "sheet": None},
            self.result["defined_names"],
        )

    def test_sheet_local_names_of_the_same_spelling_both_survive(self):
        local = [entry for entry in self.result["defined_names"] if entry["name"] == "rate"]
        self.assertEqual(
            [("Rates", "Rates!$B$1", 0), ("Summary", "Summary!$A$1", 1)],
            [(entry["sheet"], entry["reference"], entry["local_sheet_id"]) for entry in local],
        )
        self.assertEqual({"sheet"}, {entry["scope"] for entry in local})

    def test_chart_series_references_are_captured(self):
        self.assertEqual(2, len(self.result["charts"]))
        chart = self.result["charts"][0]
        self.assertEqual("xl/charts/chart1.xml", chart["part"])
        self.assertEqual(
            [
                {
                    "index": 0,
                    "name_ref": "Rates!$A$2",
                    "categories_ref": "Rates!$A$1:$A$4",
                    "values_ref": "Rates!$B$1:$B$4",
                    "x_ref": None,
                    "y_ref": None,
                    "bubble_size_ref": None,
                    "plotted_refs": ["Rates!$A$1:$A$4", "Rates!$B$1:$B$4"],
                }
            ],
            chart["series"],
        )

    def test_scatter_series_coordinate_references_are_captured(self):
        scatter = self.result["charts"][1]["series"][0]
        self.assertEqual("Rates!$A$1:$A$4", scatter["x_ref"])
        self.assertEqual("Rates!$B$1:$B$4", scatter["y_ref"])
        self.assertIsNone(scatter["categories_ref"])
        self.assertIsNone(scatter["values_ref"])
        self.assertEqual(["Rates!$A$1:$A$4", "Rates!$B$1:$B$4"], scatter["plotted_refs"])

    def test_bubble_series_keeps_its_size_reference(self):
        bubble = self.result["charts"][1]["series"][1]
        self.assertEqual("Summary!$C$1", bubble["bubble_size_ref"])
        self.assertEqual(
            ["Summary!$A$1", "Summary!$B$1", "Summary!$C$1"], bubble["plotted_refs"]
        )

    def test_a_series_with_no_reference_reports_no_plotted_range(self):
        bare = self.root / "bare-series.xlsx"
        _write_workbook(bare, with_chart=False)
        with zipfile.ZipFile(bare, "a") as archive:
            archive.writestr(
                "xl/charts/chart1.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
                "<c:chart><c:plotArea><c:lineChart><c:ser><c:idx val=\"0\"/></c:ser>"
                "</c:lineChart></c:plotArea></c:chart></c:chartSpace>",
            )
        series = capture_xlsx(bare)["charts"][0]["series"][0]
        self.assertEqual([], series["plotted_refs"])
        self.assertIsNone(series["values_ref"])

    def test_source_pointer_carries_the_file_digest(self):
        expected = hashlib.sha256(self.workbook.read_bytes()).hexdigest()
        self.assertEqual(expected, self.result["source"]["sha256"])
        self.assertEqual("calc.xlsx", self.result["source"]["name"])

    def test_corpus_relative_path_is_reported_against_the_given_root(self):
        result = capture_xlsx(self.workbook, corpus_root=self.root)
        self.assertEqual("calc.xlsx", result["source"]["corpus_relative_path"])
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_absolute_path_is_not_emitted_without_a_corpus_root(self):
        self.assertIsNone(self.result["source"]["corpus_relative_path"])
        self.assertNotIn(str(self.root), json.dumps(self.result))

    def test_remaining_known_losses_are_declared_even_when_capture_succeeds(self):
        coverage = self.result["coverage"]
        self.assertEqual("xlsx-formula-chart", coverage["lane"])
        self.assertIn("formulas", coverage["captured"])
        self.assertIn("chart series references", coverage["captured"])
        for loss in ("cell formatting", "embedded images", "pivot caches", "VBA macros"):
            self.assertIn(loss, coverage["known_loss"])

    def test_workbook_without_charts_reports_an_empty_chart_list_not_a_claim(self):
        plain = self.root / "plain.xlsx"
        _write_workbook(plain, with_chart=False)
        result = capture_xlsx(plain)
        self.assertEqual([], result["charts"])
        self.assertEqual(0, result["chart_count"])

    def test_a_non_zip_file_is_refused_with_a_clear_error(self):
        broken = self.root / "not-a-workbook.xlsx"
        broken.write_bytes(b"plain text, not an OOXML package")
        with self.assertRaises(ValueError) as caught:
            capture_xlsx(broken)
        self.assertIn("not an OOXML package", str(caught.exception))

    def test_a_zip_without_a_workbook_part_is_refused(self):
        empty = self.root / "empty.xlsx"
        with zipfile.ZipFile(empty, "w") as archive:
            archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        with self.assertRaises(ValueError) as caught:
            capture_xlsx(empty)
        self.assertIn("xl/workbook.xml", str(caught.exception))

    def test_cli_emits_json_on_stdout(self):
        completed = subprocess.run(
            [sys.executable, str(RESOURCE), str(self.workbook)],
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(4, payload["formula_count"])


if __name__ == "__main__":
    unittest.main()
