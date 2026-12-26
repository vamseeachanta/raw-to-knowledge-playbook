"""Capture pptx diagrams, charts, pictures and speaker notes straight from the OOXML parts.

Why this lane exists
--------------------
The text lane reads a pptx as slide text and tables, so an engineering deck
arrives faithful but incomplete: the drawn diagram (which box connects to which),
the plotted numbers, the pictures and the speaker notes are dropped. This
resource closes the deterministic half of that gap (issue #33, the confidence
programme) and records what its own lane still does not capture.

Method
------
A pptx file is a ZIP of XML parts (ECMA-376 Part 1, PresentationML; Part 2 OPC).
Nothing here is inferred: every reported value is read from a part.

- Slide order: ``ppt/presentation.xml`` ``<p:sldIdLst>``, each ``r:id`` resolved
  through ``ppt/_rels/presentation.xml.rels``. The rels file order is not used.
- Shapes: every ``<p:sp>`` in the slide shape tree, nested groups included, with
  its id, name, preset geometry (``custom`` for a freeform), placeholder type,
  frame in EMU and text kept as one string per paragraph (runs joined).
- Connectors: every ``<p:cxnSp>`` with its ``a:stCxn`` and ``a:endCxn`` glue
  points, resolved to the name of the shape with that id on the same slide. A
  connector end that is not glued is reported as ``not established``: its
  position alone does not say what it joins.
- Groups: every ``<p:grpSp>`` with the ids of its direct members; each member
  carries the id of its group.
- Pictures: every ``<p:pic>`` with its alt text and the media part its
  ``r:embed`` names, with that part's size and sha256 (``inventory-only``: the
  pixels are not read). A linked picture (``r:link`` or an external target)
  reports its bytes as ``not established``.
- Charts: a ``<c:chart>`` graphic frame resolved to its chart part; each series
  with its name, category and value references and the cached values as
  published in ``c:strCache``/``c:numCache`` (strings, no unit conversion).
- SmartArt: a ``<dgm:relIds>`` graphic frame resolved to its data-model part;
  nodes (``dgm:pt`` with text) and links (``dgm:cxn``, type ``parOf`` when the
  attribute is absent, per the schema default).
- Speaker notes: the slide's ``notesSlide`` relationship, text from the ``body``
  placeholder only (the slide image and slide number placeholders are not notes).

Provenance: the result carries the file sha256 and, when a corpus root is given,
the corpus-relative path. No absolute host path is ever emitted.

Still not captured by this lane (declared in every result, never silently
dropped): picture contents, freeform path coordinates, SmartArt layout and
drawing, embedded OLE objects and their workbooks, equations, ink, media,
animation and transitions, theme and text formatting, and slide masters and
layouts.

Usage
-----
``python3 pptx_diagram_capture.py <deck.pptx> [--corpus-root $CORPUS_ROOT]``
prints the capture as JSON on stdout. Python 3 standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import sys
import xml.etree.ElementTree as ElementTree
import zipfile
from pathlib import Path
from typing import Any

__all__ = ["capture_pptx", "CAPTURED", "KNOWN_LOSS", "LANE"]

LANE = "pptx-diagram-chart-notes"

CAPTURED = (
    "slide order",
    "shape text by paragraph",
    "shape geometry, placeholder and frame",
    "connector glue points resolved to shape names",
    "group membership",
    "picture inventory with sha256 and alt text",
    "chart series references and cached values",
    "SmartArt nodes and links",
    "speaker notes",
)

KNOWN_LOSS = (
    "picture contents (pixels are not read; no vision pass)",
    "freeform path coordinates",
    "SmartArt layout and drawing",
    "embedded OLE objects and chart workbooks",
    "equations",
    "ink",
    "audio and video",
    "animation and transitions",
    "theme and text formatting",
    "slide masters and layouts",
)

NOT_ESTABLISHED = "not established"
PRESENTATION_PART = "ppt/presentation.xml"
PRESENTATION_RELS_PART = "ppt/_rels/presentation.xml.rels"

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
DGM = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
NOTES_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"

READ_LIMIT_BYTES = 64 << 20  # one part; a larger part is refused, not read


def capture_pptx(path: str | Path, corpus_root: str | Path | None = None) -> dict[str, Any]:
    """Read diagrams, charts, pictures and notes from a pptx file.

    Raises ValueError when the file is not an OOXML package or holds no
    presentation part. Never raises on a deck that simply has none of them.
    """
    source = Path(path)
    digest = _sha256_file(source)
    try:
        archive = zipfile.ZipFile(source)
    except zipfile.BadZipFile as error:
        raise ValueError(f"{source.name} is not an OOXML package (not a ZIP): {error}") from error
    with archive:
        names = set(archive.namelist())
        if PRESENTATION_PART not in names:
            raise ValueError(f"{source.name} holds no {PRESENTATION_PART} part; it is not a presentation")
        presentation = _parse(archive, PRESENTATION_PART)
        targets = _relationships(archive, names, PRESENTATION_PART)
        slides = []
        for number, element in enumerate(presentation.iterfind(f"{P}sldIdLst/{P}sldId"), start=1):
            relation = targets.get(element.get(f"{R}id") or "")
            slides.append(_capture_slide(archive, names, number, relation))
    counts = {"slides": len(slides)}
    for key in ("shapes", "connectors", "groups", "pictures", "charts", "smartart"):
        counts[key] = sum(len(slide.get(key, [])) for slide in slides)
    counts["notes"] = sum(1 for slide in slides if slide.get("notes"))
    return {
        "source": {
            "name": source.name,
            "sha256": digest,
            "corpus_relative_path": _corpus_relative(source, corpus_root),
        },
        "slides": slides,
        "counts": counts,
        "coverage": {
            "lane": LANE,
            "captured": list(CAPTURED),
            "known_loss": list(KNOWN_LOSS),
            "completeness": "partial",
        },
    }


def _capture_slide(
    archive: zipfile.ZipFile, names: set[str], number: int, relation: dict[str, str] | None
) -> dict[str, Any]:
    part = relation["target"] if relation else None
    if part is None or part not in names:
        return {"number": number, "part": part,
                "note": f"slide part not found in the package: {NOT_ESTABLISHED}"}
    relations = _relationships(archive, names, part)
    slide: dict[str, Any] = {"number": number, "part": part, "shapes": [], "connectors": [],
                             "groups": [], "pictures": [], "charts": [], "smartart": []}
    tree = _parse(archive, part).find(f"{P}cSld/{P}spTree")
    if tree is not None:
        _walk(tree, None, slide, archive, names, relations)
    shape_names = {shape["id"]: shape["name"] for shape in slide["shapes"]}
    shape_names.update({group["id"]: group["name"] for group in slide["groups"]})
    shape_names.update({picture["id"]: picture["name"] for picture in slide["pictures"]})
    for connector in slide["connectors"]:
        for end in ("start", "end"):
            glue = connector[end]
            if isinstance(glue, dict):
                glue["shape_name"] = shape_names.get(glue["shape_id"])
                if glue["shape_name"] is None:
                    glue["note"] = f"shape id not on this slide: {NOT_ESTABLISHED}"
    slide["notes"] = _capture_notes(archive, names, relations)
    return slide


def _walk(
    container: ElementTree.Element,
    group_id: str | None,
    slide: dict[str, Any],
    archive: zipfile.ZipFile,
    names: set[str],
    relations: dict[str, dict[str, str]],
) -> list[str]:
    """Capture the members of one shape tree or group; return their ids."""
    member_ids: list[str] = []
    for element in _children(container):
        tag = element.tag
        if tag == f"{P}sp":
            entry = _capture_shape(element)
            slide["shapes"].append(entry)
        elif tag == f"{P}cxnSp":
            entry = _capture_connector(element)
            slide["connectors"].append(entry)
        elif tag == f"{P}pic":
            entry = _capture_picture(element, archive, names, relations)
            slide["pictures"].append(entry)
        elif tag == f"{P}grpSp":
            entry = {**_identity(element, f"{P}nvGrpSpPr"), "member_ids": []}
            slide["groups"].append(entry)
            entry["member_ids"] = _walk(element, entry["id"], slide, archive, names, relations)
        elif tag == f"{P}graphicFrame":
            entry = _capture_frame(element, slide, archive, names, relations)
            if entry is None:
                continue
        else:
            continue
        entry["group_id"] = group_id
        member_ids.append(entry["id"])
    return member_ids


def _children(container: ElementTree.Element):
    """Direct children, with an mc:AlternateContent replaced by its first choice."""
    for element in container:
        if element.tag == f"{MC}AlternateContent":
            choice = element.find(f"{MC}Choice")
            if choice is None:
                choice = element.find(f"{MC}Fallback")
            if choice is not None:
                yield from choice
            continue
        yield element


def _identity(element: ElementTree.Element, holder: str) -> dict[str, Any]:
    properties = element.find(f"{holder}/{P}cNvPr")
    if properties is None:
        return {"id": None, "name": None}
    return {"id": properties.get("id"), "name": properties.get("name")}


def _capture_shape(element: ElementTree.Element) -> dict[str, Any]:
    entry = _identity(element, f"{P}nvSpPr")
    placeholder = element.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
    entry["placeholder"] = (placeholder.get("type") or "body") if placeholder is not None else None
    entry["geometry"] = _geometry(element.find(f"{P}spPr"))
    entry["frame_emu"] = _frame(element.find(f"{P}spPr/{A}xfrm"))
    entry["paragraphs"] = _paragraphs(element.find(f"{P}txBody"))
    return entry


def _capture_connector(element: ElementTree.Element) -> dict[str, Any]:
    entry = _identity(element, f"{P}nvCxnSpPr")
    entry["geometry"] = _geometry(element.find(f"{P}spPr"))
    holder = element.find(f"{P}nvCxnSpPr/{P}cNvCxnSpPr")
    for end, tag in (("start", "stCxn"), ("end", "endCxn")):
        glue = holder.find(f"{A}{tag}") if holder is not None else None
        entry[end] = (
            {"shape_id": glue.get("id"), "site": glue.get("idx")}
            if glue is not None and glue.get("id") else NOT_ESTABLISHED
        )
    return entry


def _capture_picture(
    element: ElementTree.Element,
    archive: zipfile.ZipFile,
    names: set[str],
    relations: dict[str, dict[str, str]],
) -> dict[str, Any]:
    entry = _identity(element, f"{P}nvPicPr")
    properties = element.find(f"{P}nvPicPr/{P}cNvPr")
    entry["alt_text"] = properties.get("descr") if properties is not None else None
    entry.update({"lane": "inventory-only", "part": None, "size": None, "sha256": None,
                  "target_mode": "internal"})
    blip = element.find(f"{P}blipFill/{A}blip")
    embed = blip.get(f"{R}embed") if blip is not None else None
    relation = relations.get(embed or "")
    if blip is not None and (blip.get(f"{R}link") or (relation and relation["mode"] == "External")):
        entry["target_mode"] = "external"
        entry["note"] = f"linked picture, bytes not in the package: {NOT_ESTABLISHED}"
        return entry
    if relation is None or relation["target"] not in names:
        entry["note"] = f"picture part not found in the package: {NOT_ESTABLISHED}"
        return entry
    data = _read(archive, relation["target"])
    entry.update({"part": relation["target"], "size": len(data),
                  "sha256": hashlib.sha256(data).hexdigest()})
    return entry


def _capture_frame(
    element: ElementTree.Element,
    slide: dict[str, Any],
    archive: zipfile.ZipFile,
    names: set[str],
    relations: dict[str, dict[str, str]],
) -> dict[str, Any] | None:
    """A chart or SmartArt frame; other frames (tables, OLE) belong to other lanes."""
    identity = _identity(element, f"{P}nvGraphicFramePr")
    data = element.find(f"{A}graphic/{A}graphicData")
    if data is None:
        return None
    chart = data.find(f"{C}chart")
    if chart is not None:
        entry = {**identity, **_resolved(chart.get(f"{R}id"), names, relations)}
        entry["series"] = _chart_series(_parse(archive, entry["part"])) if entry["part"] else []
        slide["charts"].append(entry)
        return entry
    diagram = data.find(f"{DGM}relIds")
    if diagram is not None:
        entry = {**identity, **_resolved(diagram.get(f"{R}dm"), names, relations),
                 "nodes": [], "links": []}
        if entry["part"]:
            entry.update(_smartart(_parse(archive, entry["part"])))
        slide["smartart"].append(entry)
        return entry
    return None


def _resolved(rid: str | None, names: set[str], relations: dict[str, dict[str, str]]) -> dict[str, Any]:
    relation = relations.get(rid or "")
    if relation is None or relation["target"] not in names:
        return {"part": None, "note": f"part not found in the package: {NOT_ESTABLISHED}"}
    return {"part": relation["target"]}


def _chart_series(root: ElementTree.Element) -> list[dict[str, Any]]:
    series = []
    for index, element in enumerate(root.iter(f"{C}ser")):
        entry: dict[str, Any] = {"index": index}
        for key, tag in (("name", "tx"), ("categories", "cat"), ("values", "val"),
                         ("x", "xVal"), ("y", "yVal")):
            holder = element.find(f"{C}{tag}")
            formula = holder.find(f".//{C}f") if holder is not None else None
            entry[f"{key}_ref"] = (formula.text or "").strip() or None if formula is not None else None
            entry[f"{key}_cache"] = (
                [(point.findtext(f"{C}v") or "") for point in holder.iter(f"{C}pt")]
                if holder is not None else []
            )
        series.append(entry)
    return series


def _smartart(root: ElementTree.Element) -> dict[str, list[dict[str, Any]]]:
    nodes = []
    for point in root.iterfind(f"{DGM}ptLst/{DGM}pt"):
        if (point.get("type") or "node") != "node":
            continue
        text = "\n".join(_paragraphs(point.find(f"{DGM}t")))
        nodes.append({"model_id": point.get("modelId"), "text": text})
    links = [
        {"source": link.get("srcId"), "target": link.get("destId"), "type": link.get("type") or "parOf"}
        for link in root.iterfind(f"{DGM}cxnLst/{DGM}cxn")
    ]
    return {"nodes": nodes, "links": links}


def _capture_notes(
    archive: zipfile.ZipFile, names: set[str], relations: dict[str, dict[str, str]]
) -> dict[str, Any] | None:
    relation = next((item for item in relations.values() if item["type"] == NOTES_TYPE), None)
    if relation is None or relation["target"] not in names:
        return None
    tree = _parse(archive, relation["target"])
    paragraphs: list[str] = []
    for shape in tree.iter(f"{P}sp"):
        placeholder = shape.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
        if placeholder is not None and (placeholder.get("type") or "body") == "body":
            paragraphs.extend(_paragraphs(shape.find(f"{P}txBody")))
    return {"part": relation["target"], "paragraphs": paragraphs}


def _paragraphs(body: ElementTree.Element | None) -> list[str]:
    if body is None:
        return []
    texts = []
    for paragraph in body.iterfind(f"{A}p"):
        text = "".join(run.text or "" for run in paragraph.iter(f"{A}t"))
        if text:
            texts.append(text)
    return texts


def _geometry(properties: ElementTree.Element | None) -> str | None:
    if properties is None:
        return None
    preset = properties.find(f"{A}prstGeom")
    if preset is not None:
        return preset.get("prst")
    return "custom" if properties.find(f"{A}custGeom") is not None else None


def _frame(transform: ElementTree.Element | None) -> dict[str, int] | None:
    if transform is None:
        return None
    offset, extent = transform.find(f"{A}off"), transform.find(f"{A}ext")
    if offset is None or extent is None:
        return None
    try:
        return {"x": int(offset.get("x")), "y": int(offset.get("y")),
                "cx": int(extent.get("cx")), "cy": int(extent.get("cy"))}
    except (TypeError, ValueError):
        return None


def _relationships(archive: zipfile.ZipFile, names: set[str], part: str) -> dict[str, dict[str, str]]:
    folder, file_name = posixpath.split(part)
    rels_part = posixpath.join(folder, "_rels", f"{file_name}.rels")
    if rels_part not in names:
        return {}
    relations: dict[str, dict[str, str]] = {}
    for element in _parse(archive, rels_part).iterfind(f"{PKG}Relationship"):
        identifier, target = element.get("Id"), element.get("Target") or ""
        if not identifier or not target:
            continue
        mode = element.get("TargetMode") or "Internal"
        if mode != "External":
            target = (target.lstrip("/") if target.startswith("/")
                      else posixpath.normpath(posixpath.join(folder, target)))
        relations[identifier] = {"target": target, "type": element.get("Type") or "", "mode": mode}
    return relations


def _read(archive: zipfile.ZipFile, part: str) -> bytes:
    info = archive.getinfo(part)
    if info.file_size > READ_LIMIT_BYTES:
        raise ValueError(f"{part} is {info.file_size} bytes, over the {READ_LIMIT_BYTES} byte read limit")
    return archive.read(part)


def _parse(archive: zipfile.ZipFile, part: str) -> ElementTree.Element:
    return ElementTree.fromstring(_read(archive, part))  # noqa: S314 - package part, size limited


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _corpus_relative(source: Path, corpus_root: str | Path | None) -> str | None:
    if corpus_root is None:
        return None
    try:
        return source.resolve().relative_to(Path(corpus_root).resolve()).as_posix()
    except ValueError:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", help="deck to read")
    parser.add_argument("--corpus-root", default=None,
                        help="corpus root, so the result carries a corpus-relative path")
    arguments = parser.parse_args(argv)
    result = capture_pptx(arguments.path, corpus_root=arguments.corpus_root)
    json.dump(result, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
