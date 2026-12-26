"""Write the synthetic gold-case document docx-text-table-synthetic-01 (issue #33).

The document is written part by part as OOXML XML (ECMA-376 Part 1,
WordprocessingML), with fixed ZIP entry times, so the same bytes come out on
every run and no corpus file is needed. It holds only the parts the docx text
and table lane reads (the main document part, the package relationships and the
content types); it carries no styles part, so the heading style id is not
resolved to a name. The values a reader takes from it are listed by hand in
``expected.json``.

Body, in order:

1. a paragraph in style ``Heading1``: "Pump test summary";
2. a paragraph split over three runs: "Flow rate was ", "42.5", " m3/h.";
3. a paragraph with a tab: "Item", tab, "Value";
4. a paragraph with a tracked change: "Status: ", the deleted run "draft" and
   the inserted run "approved", so the text as accepted is "Status: approved";
5. a four-row, three-column table. Row 1 is the header (Stage, Pressure (bar),
   Note). The Note cell of rows 2 and 3 is one vertically merged cell reading
   "Within limit": row 2 starts the merge, row 3 continues it. Row 4 has a cell
   spanning the first two grid columns ("Total stages") and "2" in the third;
6. after the table, a paragraph: "End of summary."

Usage: ``python3 build_document.py <out.docx>``. Python 3 standard library only.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

FIXED_TIME = (1980, 1, 1, 0, 0, 0)

HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
RELS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_DOCUMENT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
WML = "application/vnd.openxmlformats-officedocument.wordprocessingml."

CONTENT_TYPES = (
    HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    f'<Override PartName="/word/document.xml" ContentType="{WML}document.main+xml"/>'
    "</Types>"
)

ROOT_RELS = (
    HEAD + f'<Relationships xmlns="{RELS_NS}">'
    f'<Relationship Id="rId1" Type="{OFFICE_DOCUMENT}" Target="word/document.xml"/>'
    "</Relationships>"
)


def _run(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def _cell(text: str, width: int = 2400, extra: str = "") -> str:
    paragraph = f"<w:p>{_run(text)}</w:p>" if text else "<w:p/>"
    return f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{extra}</w:tcPr>{paragraph}</w:tc>'


TABLE = (
    "<w:tbl>"
    '<w:tblPr><w:tblW w:w="7200" w:type="dxa"/></w:tblPr>'
    '<w:tblGrid><w:gridCol w:w="2400"/><w:gridCol w:w="2400"/><w:gridCol w:w="2400"/></w:tblGrid>'
    f'<w:tr>{_cell("Stage")}{_cell("Pressure (bar)")}{_cell("Note")}</w:tr>'
    f'<w:tr>{_cell("Stage 1")}{_cell("12.0")}{_cell("Within limit", extra="<w:vMerge w:val=\"restart\"/>")}</w:tr>'
    f'<w:tr>{_cell("Stage 2")}{_cell("14.5")}{_cell("", extra="<w:vMerge/>")}</w:tr>'
    f'<w:tr>{_cell("Total stages", 4800, "<w:gridSpan w:val=\"2\"/>")}{_cell("2")}</w:tr>'
    "</w:tbl>"
)

DOCUMENT = (
    HEAD + f'<w:document xmlns:w="{W_NS}"><w:body>'
    f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>{_run("Pump test summary")}</w:p>'
    f'<w:p>{_run("Flow rate was ")}{_run("42.5")}{_run(" m3/h.")}</w:p>'
    '<w:p><w:r><w:t>Item</w:t><w:tab/><w:t>Value</w:t></w:r></w:p>'
    f'<w:p>{_run("Status: ")}'
    '<w:del w:id="1" w:author="Synthetic" w:date="2026-12-26T00:00:00Z">'
    '<w:r><w:delText>draft</w:delText></w:r></w:del>'
    '<w:ins w:id="2" w:author="Synthetic" w:date="2026-12-26T00:00:00Z">'
    f'{_run("approved")}</w:ins></w:p>'
    f"{TABLE}"
    f'<w:p>{_run("End of summary.")}</w:p>'
    '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/></w:sectPr>'
    "</w:body></w:document>"
)

PARTS = (
    ("[Content_Types].xml", CONTENT_TYPES),
    ("_rels/.rels", ROOT_RELS),
    ("word/document.xml", DOCUMENT),
)


def build_document(out: str | Path) -> Path:
    """Write the gold-case document to ``out`` and return its path."""
    target = Path(out)
    with zipfile.ZipFile(target, "w") as archive:
        for name, text in PARTS:
            info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, text.encode("utf-8"))
    return target


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: build_document.py <out.docx>")
    print(build_document(sys.argv[1]).name)
