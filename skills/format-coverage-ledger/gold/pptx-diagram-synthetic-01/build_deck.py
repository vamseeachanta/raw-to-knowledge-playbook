"""Write the synthetic gold-case deck pptx-diagram-synthetic-01 (issue #33).

The deck is written part by part as OOXML XML, with fixed ZIP entry times, so
the same bytes come out on every run and no corpus file is needed. It holds only
the parts the pptx diagram, chart and notes lane reads (presentation, slides,
one chart part and one notes slide, with their relationships and content
types); it carries no slide master or layout, so it is not claimed to open in a
presentation application. The values a reader takes from it are listed by hand
in ``expected.json``.

Slide 1 draws a three-box flow: Wellhead, Separator and Export Pump. Connector
``Flow 1`` is glued at both ends (Wellhead to Separator). Connector ``Flow 2`` is
glued to Separator at its start; its end is drawn up to the Export Pump box
(the line's frame ends at the box's left edge) but is not glued, which is how a
hand-drawn line often arrives. Slide 1 carries two paragraphs of speaker notes.
Slide 2 holds one bar chart, ``Rates``, with a single series ``Oil rate`` over
three months whose values are in the chart part's string and number caches.

Usage: ``python3 build_deck.py <out.pptx>``. Python 3 standard library only.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

FIXED_TIME = (1980, 1, 1, 0, 0, 0)

HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
NS = (
    ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    ' xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
)
RELS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
PML = "application/vnd.openxmlformats-officedocument.presentationml."

CONTENT_TYPES = (
    HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    f'<Override PartName="/ppt/presentation.xml" ContentType="{PML}presentation.main+xml"/>'
    f'<Override PartName="/ppt/slides/slide1.xml" ContentType="{PML}slide+xml"/>'
    f'<Override PartName="/ppt/slides/slide2.xml" ContentType="{PML}slide+xml"/>'
    f'<Override PartName="/ppt/notesSlides/notesSlide1.xml" ContentType="{PML}notesSlide+xml"/>'
    '<Override PartName="/ppt/charts/chart1.xml"'
    ' ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/>'
    "</Types>"
)

ROOT_RELS = (
    HEAD + f'<Relationships xmlns="{RELS_NS}">'
    f'<Relationship Id="rId1" Type="{REL}officeDocument" Target="ppt/presentation.xml"/>'
    "</Relationships>"
)

PRESENTATION = (
    HEAD + f"<p:presentation{NS}><p:sldIdLst>"
    '<p:sldId id="256" r:id="rId1"/>'
    '<p:sldId id="257" r:id="rId2"/>'
    "</p:sldIdLst></p:presentation>"
)

PRESENTATION_RELS = (
    HEAD + f'<Relationships xmlns="{RELS_NS}">'
    f'<Relationship Id="rId1" Type="{REL}slide" Target="slides/slide1.xml"/>'
    f'<Relationship Id="rId2" Type="{REL}slide" Target="slides/slide2.xml"/>'
    "</Relationships>"
)

TREE_HEAD = (
    '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
)


def _box(shape_id: int, name: str, text: str, x: int) -> str:
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="{name}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{x}" y="1828800"/><a:ext cx="1828800" cy="914400"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
        f"<p:txBody><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>"
    )


def _connector(shape_id: int, name: str, x: int, glue: str) -> str:
    return (
        f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{shape_id}" name="{name}"/>'
        f"<p:cNvCxnSpPr>{glue}</p:cNvCxnSpPr><p:nvPr/></p:nvCxnSpPr>"
        f'<p:spPr><a:xfrm><a:off x="{x}" y="2286000"/><a:ext cx="914400" cy="0"/></a:xfrm>'
        '<a:prstGeom prst="straightConnector1"><a:avLst/></a:prstGeom></p:spPr></p:cxnSp>'
    )


# Boxes at x = 0.5, 3.5 and 6.5 in (457200, 3200400, 5943600 EMU), each 2 in
# (1828800 EMU) wide; each connector spans the 1 in gap between two boxes, so
# Flow 2 ends at the left edge of Export Pump without being glued to it.
SLIDE1 = (
    HEAD + f"<p:sld{NS}><p:cSld><p:spTree>" + TREE_HEAD
    + _box(2, "Wellhead", "Wellhead", 457200)
    + _box(3, "Separator", "Separator", 3200400)
    + _box(4, "Export Pump", "Export Pump", 5943600)
    + _connector(5, "Flow 1", 2286000, '<a:stCxn id="2" idx="3"/><a:endCxn id="3" idx="1"/>')
    + _connector(6, "Flow 2", 5029200, '<a:stCxn id="3" idx="3"/>')
    + "</p:spTree></p:cSld></p:sld>"
)

SLIDE1_RELS = (
    HEAD + f'<Relationships xmlns="{RELS_NS}">'
    f'<Relationship Id="rId1" Type="{REL}notesSlide" Target="../notesSlides/notesSlide1.xml"/>'
    "</Relationships>"
)

NOTES1 = (
    HEAD + f"<p:notes{NS}><p:cSld><p:spTree>" + TREE_HEAD
    + '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder 1"/><p:cNvSpPr/>'
    '<p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>'
    + '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notes Placeholder 2"/><p:cNvSpPr/>'
    '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/>'
    "<p:txBody><a:bodyPr/>"
    "<a:p><a:r><a:t>Flow runs left to right.</a:t></a:r></a:p>"
    "<a:p><a:r><a:t>The pump line is drawn, </a:t></a:r><a:r><a:t>not glued.</a:t></a:r></a:p>"
    "</p:txBody></p:sp>"
    + "</p:spTree></p:cSld></p:notes>"
)

SLIDE2 = (
    HEAD + f"<p:sld{NS}><p:cSld><p:spTree>" + TREE_HEAD
    + '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="2" name="Rates"/><p:cNvGraphicFramePr/>'
    "<p:nvPr/></p:nvGraphicFramePr><p:xfrm/><a:graphic>"
    '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
    '<c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" r:id="rId1"/>'
    "</a:graphicData></a:graphic></p:graphicFrame>"
    + "</p:spTree></p:cSld></p:sld>"
)

SLIDE2_RELS = (
    HEAD + f'<Relationships xmlns="{RELS_NS}">'
    f'<Relationship Id="rId1" Type="{REL}chart" Target="../charts/chart1.xml"/>'
    "</Relationships>"
)

CHART1 = (
    HEAD + '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
    "<c:chart><c:plotArea><c:barChart><c:barDir val=\"col\"/>"
    '<c:ser><c:idx val="0"/><c:order val="0"/>'
    "<c:tx><c:strRef><c:f>Sheet1!$B$1</c:f><c:strCache><c:ptCount val=\"1\"/>"
    '<c:pt idx="0"><c:v>Oil rate</c:v></c:pt></c:strCache></c:strRef></c:tx>'
    "<c:cat><c:strRef><c:f>Sheet1!$A$2:$A$4</c:f><c:strCache><c:ptCount val=\"3\"/>"
    '<c:pt idx="0"><c:v>Jan</c:v></c:pt><c:pt idx="1"><c:v>Feb</c:v></c:pt>'
    '<c:pt idx="2"><c:v>Mar</c:v></c:pt></c:strCache></c:strRef></c:cat>'
    "<c:val><c:numRef><c:f>Sheet1!$B$2:$B$4</c:f><c:numCache><c:ptCount val=\"3\"/>"
    '<c:pt idx="0"><c:v>120</c:v></c:pt><c:pt idx="1"><c:v>135</c:v></c:pt>'
    '<c:pt idx="2"><c:v>128</c:v></c:pt></c:numCache></c:numRef></c:val>'
    "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
)

PARTS = (
    ("[Content_Types].xml", CONTENT_TYPES),
    ("_rels/.rels", ROOT_RELS),
    ("ppt/presentation.xml", PRESENTATION),
    ("ppt/_rels/presentation.xml.rels", PRESENTATION_RELS),
    ("ppt/slides/slide1.xml", SLIDE1),
    ("ppt/slides/_rels/slide1.xml.rels", SLIDE1_RELS),
    ("ppt/notesSlides/notesSlide1.xml", NOTES1),
    ("ppt/slides/slide2.xml", SLIDE2),
    ("ppt/slides/_rels/slide2.xml.rels", SLIDE2_RELS),
    ("ppt/charts/chart1.xml", CHART1),
)


def build_deck(out: str | Path) -> Path:
    """Write the gold-case deck to ``out`` and return its path."""
    target = Path(out)
    with zipfile.ZipFile(target, "w") as archive:
        for name, text in PARTS:
            info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, text.encode("utf-8"))
    return target


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: build_deck.py <out.pptx>")
    print(build_deck(sys.argv[1]).name)
