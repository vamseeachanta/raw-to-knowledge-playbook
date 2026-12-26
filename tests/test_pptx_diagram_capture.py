"""Tests for the dependency-free pptx diagram capture lane (issue #33).

Fixtures are synthetic decks written here as OOXML zip parts, so the test needs
no third-party reader and no corpus file. The expected shapes, connector ends,
SmartArt nodes, chart caches, notes and picture digests are the literal
contents of those parts.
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
RESOURCE = REPO_ROOT / "skills" / "format-coverage-ledger" / "resources" / "pptx_diagram_capture.py"
sys.path.insert(0, str(RESOURCE.parent))

from pptx_diagram_capture import capture_pptx  # noqa: E402

NS = (
    ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    ' xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
)
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"

CONTENT_TYPES = (
    HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Default Extension="png" ContentType="image/png"/>'
    "</Types>"
)

PRESENTATION = (
    HEAD + f"<p:presentation{NS}><p:sldIdLst>"
    '<p:sldId id="256" r:id="rId8"/>'
    '<p:sldId id="257" r:id="rId9"/>'
    "</p:sldIdLst></p:presentation>"
)

PRESENTATION_RELS = (
    HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    # Listed out of slide order: the order is the sldIdLst, not the rels file.
    f'<Relationship Id="rId9" Type="{REL}slide" Target="slides/slide2.xml"/>'
    f'<Relationship Id="rId8" Type="{REL}slide" Target="slides/slide1.xml"/>'
    "</Relationships>"
)


def _sp(shape_id, name, text_paragraphs=(), geometry="rect", placeholder=None):
    ph = f'<p:ph type="{placeholder}"/>' if placeholder else ""
    geom = f'<a:prstGeom prst="{geometry}"><a:avLst/></a:prstGeom>' if geometry else ""
    paragraphs = "".join(
        "<a:p>" + "".join(f"<a:r><a:t>{run}</a:t></a:r>" for run in runs) + "</a:p>"
        for runs in text_paragraphs
    )
    body = f"<p:txBody><a:bodyPr/>{paragraphs}</p:txBody>" if text_paragraphs else ""
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="{name}"/><p:cNvSpPr/>'
        f"<p:nvPr>{ph}</p:nvPr></p:nvSpPr>"
        '<p:spPr><a:xfrm><a:off x="914400" y="457200"/><a:ext cx="1828800" cy="914400"/></a:xfrm>'
        f"{geom}</p:spPr>{body}</p:sp>"
    )


SLIDE1 = (
    HEAD + f"<p:sld{NS}><p:cSld><p:spTree>"
    '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
    + _sp(2, "Title 1", [["Export ", "line"]], geometry=None, placeholder="title")
    + _sp(3, "Pump A", [["P-101"], ["duty"]])
    + _sp(4, "Separator", [["V-201"]], geometry="ellipse")
    # A connector glued at both ends.
    + '<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="5" name="Elbow Connector 4"/>'
    '<p:cNvCxnSpPr><a:stCxn id="3" idx="3"/><a:endCxn id="4" idx="1"/></p:cNvCxnSpPr><p:nvPr/></p:nvCxnSpPr>'
    '<p:spPr><a:prstGeom prst="bentConnector3"><a:avLst/></a:prstGeom></p:spPr></p:cxnSp>'
    # A free line: drawn, not glued, so its ends are not established.
    + '<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="6" name="Straight Connector 5"/>'
    '<p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
    '<p:spPr><a:prstGeom prst="line"><a:avLst/></a:prstGeom></p:spPr></p:cxnSp>'
    # A group holding a labelled shape and a picture.
    + '<p:grpSp><p:nvGrpSpPr><p:cNvPr id="7" name="Group 6"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
    "<p:grpSpPr/>"
    + _sp(8, "Valve", [["XV-301"]], geometry="triangle")
    + '<p:pic><p:nvPicPr><p:cNvPr id="9" name="Picture 8" descr="Skid photo"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
    '<p:blipFill><a:blip r:embed="rId2"/></p:blipFill><p:spPr/></p:pic>'
    "</p:grpSp>"
    # A chart frame and a SmartArt frame.
    + '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="10" name="Chart 9"/><p:cNvGraphicFramePr/><p:nvPr/>'
    "</p:nvGraphicFramePr><p:xfrm/><a:graphic>"
    '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
    '<c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" r:id="rId3"/>'
    "</a:graphicData></a:graphic></p:graphicFrame>"
    + '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="11" name="Diagram 10"/><p:cNvGraphicFramePr/><p:nvPr/>'
    "</p:nvGraphicFramePr><p:xfrm/><a:graphic>"
    '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/diagram">'
    '<dgm:relIds xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram"'
    ' r:dm="rId4" r:lo="rId6" r:qs="rId7" r:cs="rId10"/>'
    "</a:graphicData></a:graphic></p:graphicFrame>"
    + "</p:spTree></p:cSld></p:sld>"
)

SLIDE1_RELS = (
    HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    f'<Relationship Id="rId1" Type="{REL}slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
    f'<Relationship Id="rId2" Type="{REL}image" Target="../media/image1.png"/>'
    f'<Relationship Id="rId3" Type="{REL}chart" Target="../charts/chart1.xml"/>'
    f'<Relationship Id="rId4" Type="{REL}diagramData" Target="../diagrams/data1.xml"/>'
    f'<Relationship Id="rId5" Type="{REL}notesSlide" Target="../notesSlides/notesSlide1.xml"/>'
    "</Relationships>"
)

SLIDE2 = (
    HEAD + f"<p:sld{NS}><p:cSld><p:spTree>"
    '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
    # Glued to a shape id that is not on the slide.
    + '<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="2" name="Arrow 1"/>'
    '<p:cNvCxnSpPr><a:stCxn id="40" idx="0"/></p:cNvCxnSpPr><p:nvPr/></p:nvCxnSpPr>'
    '<p:spPr><a:prstGeom prst="straightConnector1"><a:avLst/></a:prstGeom></p:spPr></p:cxnSp>'
    + '<p:pic><p:nvPicPr><p:cNvPr id="3" name="Linked 2"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
    '<p:blipFill><a:blip r:link="rId2"/></p:blipFill><p:spPr/></p:pic>'
    + "</p:spTree></p:cSld></p:sld>"
)

SLIDE2_RELS = (
    HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    f'<Relationship Id="rId2" Type="{REL}image" Target="https://example.org/a.png" TargetMode="External"/>'
    "</Relationships>"
)

NOTES1 = (
    HEAD + f"<p:notes{NS}><p:cSld><p:spTree>"
    '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
    + _sp(2, "Slide Image Placeholder 1", (), geometry=None, placeholder="sldImg")
    + _sp(3, "Notes Placeholder 2", [["Head from the vendor curve."], ["Check NPSH."]],
          geometry=None, placeholder="body")
    + _sp(4, "Slide Number Placeholder 3", [["1"]], geometry=None, placeholder="sldNum")
    + "</p:spTree></p:cSld></p:notes>"
)

CHART1 = (
    HEAD + '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
    "<c:chart><c:plotArea><c:barChart><c:ser><c:idx val=\"0\"/>"
    "<c:tx><c:strRef><c:f>Sheet1!$B$1</c:f><c:strCache><c:ptCount val=\"1\"/>"
    '<c:pt idx="0"><c:v>Head m</c:v></c:pt></c:strCache></c:strRef></c:tx>'
    "<c:cat><c:strRef><c:f>Sheet1!$A$2:$A$3</c:f><c:strCache><c:ptCount val=\"2\"/>"
    '<c:pt idx="0"><c:v>Q1</c:v></c:pt><c:pt idx="1"><c:v>Q2</c:v></c:pt>'
    "</c:strCache></c:strRef></c:cat>"
    "<c:val><c:numRef><c:f>Sheet1!$B$2:$B$3</c:f><c:numCache><c:ptCount val=\"2\"/>"
    '<c:pt idx="0"><c:v>42.5</c:v></c:pt><c:pt idx="1"><c:v>38</c:v></c:pt>'
    "</c:numCache></c:numRef></c:val>"
    "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
)

DIAGRAM_DATA1 = (
    HEAD + '<dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram"'
    ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dgm:ptLst>'
    '<dgm:pt modelId="{0}" type="doc"><dgm:t><a:bodyPr/><a:p/></dgm:t></dgm:pt>'
    '<dgm:pt modelId="{1}"><dgm:t><a:bodyPr/><a:p><a:r><a:t>Wellhead</a:t></a:r></a:p></dgm:t></dgm:pt>'
    '<dgm:pt modelId="{2}"><dgm:t><a:bodyPr/><a:p><a:r><a:t>Manifold</a:t></a:r></a:p></dgm:t></dgm:pt>'
    '<dgm:pt modelId="{9}" type="parTrans" cxnId="{c1}"/>'
    "</dgm:ptLst><dgm:cxnLst>"
    '<dgm:cxn modelId="{c1}" srcId="{0}" destId="{1}" srcOrd="0" destOrd="0"/>'
    '<dgm:cxn modelId="{c2}" srcId="{0}" destId="{2}" srcOrd="1" destOrd="0"/>'
    "</dgm:cxnLst></dgm:dataModel>"
)

IMAGE1 = b"\x89PNG\r\n\x1a\nsynthetic-image-bytes"


def write_deck(path: Path, parts: dict[str, str | bytes]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)


DECK_PARTS = {
    "[Content_Types].xml": CONTENT_TYPES,
    "ppt/presentation.xml": PRESENTATION,
    "ppt/_rels/presentation.xml.rels": PRESENTATION_RELS,
    "ppt/slides/slide1.xml": SLIDE1,
    "ppt/slides/_rels/slide1.xml.rels": SLIDE1_RELS,
    "ppt/slides/slide2.xml": SLIDE2,
    "ppt/slides/_rels/slide2.xml.rels": SLIDE2_RELS,
    "ppt/notesSlides/notesSlide1.xml": NOTES1,
    "ppt/charts/chart1.xml": CHART1,
    "ppt/diagrams/data1.xml": DIAGRAM_DATA1,
    "ppt/media/image1.png": IMAGE1,
}


class PptxDiagramCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.deck = cls.root / "decks" / "layout.pptx"
        cls.deck.parent.mkdir()
        write_deck(cls.deck, DECK_PARTS)
        cls.result = capture_pptx(cls.deck, corpus_root=cls.root)
        cls.slide1, cls.slide2 = cls.result["slides"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def shape(self, name):
        return next(item for item in self.slide1["shapes"] if item["name"] == name)

    def test_slides_follow_the_presentation_order_not_the_rels_order(self):
        self.assertEqual(["ppt/slides/slide1.xml", "ppt/slides/slide2.xml"],
                         [slide["part"] for slide in self.result["slides"]])
        self.assertEqual([1, 2], [slide["number"] for slide in self.result["slides"]])

    def test_shape_text_keeps_paragraphs_and_joins_runs(self):
        self.assertEqual(["Export line"], self.shape("Title 1")["paragraphs"])
        self.assertEqual(["P-101", "duty"], self.shape("Pump A")["paragraphs"])

    def test_shape_geometry_placeholder_and_position_are_read(self):
        pump = self.shape("Pump A")
        self.assertEqual("rect", pump["geometry"])
        self.assertEqual({"x": 914400, "y": 457200, "cx": 1828800, "cy": 914400}, pump["frame_emu"])
        self.assertEqual("title", self.shape("Title 1")["placeholder"])
        self.assertEqual("ellipse", self.shape("Separator")["geometry"])

    def test_glued_connector_resolves_both_ends_to_shape_names(self):
        connector = next(c for c in self.slide1["connectors"] if c["name"] == "Elbow Connector 4")
        self.assertEqual("bentConnector3", connector["geometry"])
        self.assertEqual({"shape_id": "3", "shape_name": "Pump A", "site": "3"}, connector["start"])
        self.assertEqual({"shape_id": "4", "shape_name": "Separator", "site": "1"}, connector["end"])

    def test_free_line_reports_its_ends_as_not_established(self):
        connector = next(c for c in self.slide1["connectors"] if c["name"] == "Straight Connector 5")
        self.assertEqual("not established", connector["start"])
        self.assertEqual("not established", connector["end"])

    def test_connector_glued_to_a_missing_shape_keeps_the_id_without_a_name(self):
        (connector,) = self.slide2["connectors"]
        self.assertEqual({"shape_id": "40", "shape_name": None, "site": "0",
                          "note": "shape id not on this slide: not established"}, connector["start"])
        self.assertEqual("not established", connector["end"])

    def test_group_members_are_captured_and_recorded_on_the_group(self):
        (group,) = self.slide1["groups"]
        self.assertEqual("Group 6", group["name"])
        self.assertEqual(["8", "9"], group["member_ids"])
        valve = self.shape("Valve")
        self.assertEqual(["XV-301"], valve["paragraphs"])
        self.assertEqual("7", valve["group_id"])

    def test_embedded_picture_is_inventoried_with_digest_and_alt_text(self):
        (picture,) = self.slide1["pictures"]
        self.assertEqual("Picture 8", picture["name"])
        self.assertEqual("Skid photo", picture["alt_text"])
        self.assertEqual("ppt/media/image1.png", picture["part"])
        self.assertEqual(len(IMAGE1), picture["size"])
        self.assertEqual(hashlib.sha256(IMAGE1).hexdigest(), picture["sha256"])
        self.assertEqual("inventory-only", picture["lane"])
        self.assertEqual("7", picture["group_id"])

    def test_linked_picture_is_external_and_its_bytes_are_not_established(self):
        (picture,) = self.slide2["pictures"]
        self.assertEqual("external", picture["target_mode"])
        self.assertIsNone(picture["sha256"])
        self.assertEqual("linked picture, bytes not in the package: not established", picture["note"])

    def test_chart_series_keep_references_and_cached_values_as_published(self):
        (chart,) = self.slide1["charts"]
        self.assertEqual("ppt/charts/chart1.xml", chart["part"])
        (series,) = chart["series"]
        self.assertEqual("Sheet1!$B$1", series["name_ref"])
        self.assertEqual(["Head m"], series["name_cache"])
        self.assertEqual("Sheet1!$A$2:$A$3", series["categories_ref"])
        self.assertEqual(["Q1", "Q2"], series["categories_cache"])
        self.assertEqual("Sheet1!$B$2:$B$3", series["values_ref"])
        self.assertEqual(["42.5", "38"], series["values_cache"])

    def test_smartart_nodes_and_links_come_from_the_data_model(self):
        (diagram,) = self.slide1["smartart"]
        self.assertEqual("ppt/diagrams/data1.xml", diagram["part"])
        self.assertEqual([{"model_id": "{1}", "text": "Wellhead"}, {"model_id": "{2}", "text": "Manifold"}],
                         diagram["nodes"])
        self.assertEqual([{"source": "{0}", "target": "{1}", "type": "parOf"},
                          {"source": "{0}", "target": "{2}", "type": "parOf"}], diagram["links"])

    def test_speaker_notes_come_from_the_body_placeholder_only(self):
        self.assertEqual("ppt/notesSlides/notesSlide1.xml", self.slide1["notes"]["part"])
        self.assertEqual(["Head from the vendor curve.", "Check NPSH."], self.slide1["notes"]["paragraphs"])
        self.assertIsNone(self.slide2["notes"])

    def test_totals_count_each_layer(self):
        self.assertEqual({"slides": 2, "shapes": 4, "connectors": 3, "groups": 1, "pictures": 2,
                          "charts": 1, "smartart": 1, "notes": 1}, self.result["counts"])

    def test_source_pointer_carries_digest_and_corpus_relative_path(self):
        source = self.result["source"]
        self.assertEqual(hashlib.sha256(self.deck.read_bytes()).hexdigest(), source["sha256"])
        self.assertEqual("decks/layout.pptx", source["corpus_relative_path"])

    def test_absolute_path_is_not_emitted_without_a_corpus_root(self):
        result = capture_pptx(self.deck)
        self.assertIsNone(result["source"]["corpus_relative_path"])
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_remaining_known_losses_are_declared(self):
        coverage = self.result["coverage"]
        self.assertEqual("partial", coverage["completeness"])
        self.assertIn("picture contents (pixels are not read; no vision pass)", coverage["known_loss"])
        self.assertIn("speaker notes", coverage["captured"])

    def test_a_non_zip_file_is_refused(self):
        path = self.root / "not-a-deck.pptx"
        path.write_bytes(b"plain text")
        with self.assertRaisesRegex(ValueError, "not an OOXML package"):
            capture_pptx(path)

    def test_a_zip_without_a_presentation_part_is_refused(self):
        path = self.root / "workbook.pptx"
        write_deck(path, {"[Content_Types].xml": CONTENT_TYPES, "xl/workbook.xml": "<workbook/>"})
        with self.assertRaisesRegex(ValueError, "ppt/presentation.xml"):
            capture_pptx(path)

    def test_cli_emits_json_on_stdout(self):
        completed = subprocess.run(
            [sys.executable, str(RESOURCE), str(self.deck)],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(2, json.loads(completed.stdout)["counts"]["slides"])


if __name__ == "__main__":
    unittest.main()
