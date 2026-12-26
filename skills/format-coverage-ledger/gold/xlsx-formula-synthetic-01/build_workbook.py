"""Write the synthetic gold-case workbook xlsx-formula-synthetic-01 (issue #33).

The workbook is written part by part as OOXML XML, with fixed ZIP entry times, so
the same bytes come out on every run and no corpus file is needed. The package
carries the SpreadsheetML content types and the root office-document
relationship, so a standard xlsx reader opens it too. Its formulas
are listed by hand, with the cell each one sits in, in ``expected.json``.

Usage: ``python3 build_workbook.py <out.xlsx>``. Python 3 standard library only.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

FIXED_TIME = (1980, 1, 1, 0, 0, 0)

CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Override PartName="/xl/workbook.xml"'
    ' ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml"'
    ' ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    '<Override PartName="/xl/worksheets/sheet2.xml"'
    ' ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    "</Types>"
)

ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Target="xl/workbook.xml"'
    ' Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"/>'
    "</Relationships>"
)

WORKBOOK = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    "<sheets>"
    '<sheet name="Loads" sheetId="1" r:id="rId1"/>'
    '<sheet name="Summary" sheetId="2" r:id="rId2"/>'
    "</sheets></workbook>"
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

# Loads: mass in kg (column A), weight in N (column B), weight in kN (column C).
# C3:C5 is one shared formula: C3 is the master, C4 and C5 are followers.
LOADS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
    '<row r="2"><c r="A2"><v>100</v></c><c r="B2"><f>A2*9.81</f><v>981</v></c></row>'
    '<row r="3"><c r="A3"><v>200</v></c><c r="B3"><v>1962</v></c>'
    '<c r="C3"><f t="shared" ref="C3:C5" si="0">B3/1000</f><v>1.962</v></c></row>'
    '<row r="4"><c r="B4"><v>2943</v></c><c r="C4"><f t="shared" si="0"/><v>2.943</v></c></row>'
    '<row r="5"><c r="B5"><v>3924</v></c><c r="C5"><f t="shared" si="0"/><v>3.924</v></c></row>'
    "</sheetData></worksheet>"
)

SUMMARY = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
    '<row r="1"><c r="A1"><f>SUM(Loads!C3:C5)</f><v>8.829</v></c></row>'
    '<row r="2"><c r="A2"><f>MAX(Loads!B2:B5)</f><v>3924</v></c></row>'
    '<row r="3"><c r="A3"><f t="array" ref="A3">SUM(Loads!B2:B3*2)</f><v>5886</v></c></row>'
    "</sheetData></worksheet>"
)

PARTS = (
    ("[Content_Types].xml", CONTENT_TYPES),
    ("_rels/.rels", ROOT_RELS),
    ("xl/workbook.xml", WORKBOOK),
    ("xl/_rels/workbook.xml.rels", WORKBOOK_RELS),
    ("xl/worksheets/sheet1.xml", LOADS),
    ("xl/worksheets/sheet2.xml", SUMMARY),
)


def build_workbook(out: str | Path) -> Path:
    """Write the gold-case workbook to ``out`` and return its path."""
    target = Path(out)
    with zipfile.ZipFile(target, "w") as archive:
        for name, text in PARTS:
            info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, text.encode("utf-8"))
    return target


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: build_workbook.py <out.xlsx>")
    print(build_workbook(sys.argv[1]).name)
