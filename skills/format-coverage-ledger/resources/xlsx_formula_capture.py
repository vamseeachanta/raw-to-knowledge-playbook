"""Capture xlsx formulas and chart-series references straight from the OOXML parts.

Why this lane exists
--------------------
The text/CSV lane loads an xlsx with computed values only, so a calculation
workbook arrives faithful but incomplete: the formulas that are the engineering
content, and the chart series that say which ranges were plotted, are dropped.
This resource closes the deterministic half of that gap (issue #33, the
confidence programme) and records what its own lane still does not capture.

Method
------
An xlsx file is a ZIP of XML parts (ECMA-376 Part 2 OPC). Nothing here is
inferred: every reported value is read from a part.

- Sheet names and order: ``xl/workbook.xml`` ``<sheet>`` elements, each resolved
  to its part through ``xl/_rels/workbook.xml.rels`` by relationship id.
- Formulas: worksheet ``<c><f>`` elements. A shared formula (``t="shared"``)
  states its text once on the master cell (the one carrying ``ref``); follower
  cells hold ``si`` only. Followers are reported with ``formula: None``,
  ``note: "not established"`` and the master cell, because the per-cell text of
  a follower is a translation of the master that this lane does not perform.
- Defined names: ``xl/workbook.xml`` ``<definedName>``, each with its scope.
  ``localSheetId`` is an index into the sheet order, so a sheet-local name is
  reported with that sheet's name; two names of the same spelling in different
  scopes are both kept.
- Chart series: every ``xl/charts/chart*.xml`` part, each ``<c:ser>`` with its
  name, category and value references (``<c:f>`` under ``c:tx``, ``c:cat``,
  ``c:val``) and, for scatter and bubble series, the coordinate references under
  ``c:xVal``, ``c:yVal`` and ``c:bubbleSize``. ``plotted_refs`` lists whichever
  of those a series actually carries, so a scatter chart does not read as a
  series with no plotted range.

Provenance: the result carries the file sha256 and, when a corpus root is given,
the corpus-relative path. No absolute host path is ever emitted, so the output
is safe to commit next to a public page.

Still not captured by this lane (declared in every result, never silently
dropped): cell formatting, embedded images and drawings, pivot caches, VBA
macros, external workbook links, conditional formatting, data validation and
computed values (the text/CSV lane holds those).

Usage
-----
``python3 xlsx_formula_capture.py <workbook.xlsx> [--corpus-root $CORPUS_ROOT]``
prints the capture as JSON on stdout. Python 3 standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ElementTree
import zipfile
from pathlib import Path
from typing import Any

__all__ = ["capture_xlsx", "CAPTURED", "KNOWN_LOSS", "LANE"]

LANE = "xlsx-formula-chart"

CAPTURED = (
    "formulas",
    "shared-formula masters",
    "defined names with their scope",
    "chart series references",
    "scatter and bubble coordinate references",
    "sheet names and order",
)

KNOWN_LOSS = (
    "cell formatting",
    "embedded images",
    "drawings and shapes",
    "pivot caches",
    "VBA macros",
    "external workbook links",
    "conditional formatting",
    "data validation",
    "computed cell values (held by the text/CSV lane)",
)

WORKBOOK_PART = "xl/workbook.xml"
WORKBOOK_RELS_PART = "xl/_rels/workbook.xml.rels"
CHART_PART = re.compile(r"^xl/charts/chart\d+\.xml$")

# Order of the plotted references a series may carry: category/value series first
# (bar, line, pie, area, radar), then the scatter and bubble coordinate series.
PLOTTED_KEYS = ("categories_ref", "values_ref", "x_ref", "y_ref", "bubble_size_ref")

MAIN_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
DOC_RELS_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG_RELS_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CHART_NS = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"

READ_LIMIT_BYTES = 64 << 20  # one part; a larger part is reported, not read


def capture_xlsx(path: str | Path, corpus_root: str | Path | None = None) -> dict[str, Any]:
    """Read formulas, defined names and chart-series references from an xlsx file.

    Raises ValueError when the file is not an OOXML package or holds no workbook
    part. Never raises on a workbook that simply has no formulas or charts.
    """
    source = Path(path)
    digest = _sha256(source)
    try:
        archive = zipfile.ZipFile(source)
    except zipfile.BadZipFile as error:
        raise ValueError(f"{source.name} is not an OOXML package (not a ZIP): {error}") from error
    with archive:
        names = set(archive.namelist())
        if WORKBOOK_PART not in names:
            raise ValueError(f"{source.name} holds no {WORKBOOK_PART} part; it is not a workbook")
        workbook = _parse(archive, WORKBOOK_PART)
        targets = _relationship_targets(archive, names)
        sheets = [
            _capture_sheet(archive, names, element, targets)
            for element in workbook.iterfind(f"{MAIN_NS}sheets/{MAIN_NS}sheet")
        ]
        defined_names = _capture_defined_names(workbook, [sheet["name"] for sheet in sheets])
        charts = [
            _capture_chart(archive, part)
            for part in sorted(name for name in names if CHART_PART.match(name))
        ]
    return {
        "source": {
            "name": source.name,
            "sha256": digest,
            "corpus_relative_path": _corpus_relative(source, corpus_root),
        },
        "sheets": sheets,
        "formula_count": sum(sheet["formula_count"] for sheet in sheets),
        "defined_names": defined_names,
        "charts": charts,
        "chart_count": len(charts),
        "coverage": {
            "lane": LANE,
            "captured": list(CAPTURED),
            "known_loss": list(KNOWN_LOSS),
            "completeness": "partial",
        },
    }


def _capture_sheet(
    archive: zipfile.ZipFile,
    names: set[str],
    element: ElementTree.Element,
    targets: dict[str, str],
) -> dict[str, Any]:
    name = element.get("name") or ""
    part = targets.get(element.get(f"{DOC_RELS_NS}id") or "")
    if part is None or part not in names:
        return {"name": name, "part": part, "formulas": [], "formula_count": 0,
                "note": "worksheet part not found in the package: not established"}
    formulas = _capture_formulas(_parse(archive, part))
    return {"name": name, "part": part, "formulas": formulas, "formula_count": len(formulas)}


def _capture_formulas(worksheet: ElementTree.Element) -> list[dict[str, Any]]:
    masters: dict[str, str] = {}
    entries: list[dict[str, Any]] = []
    for cell in worksheet.iterfind(f"{MAIN_NS}sheetData/{MAIN_NS}row/{MAIN_NS}c"):
        formula = cell.find(f"{MAIN_NS}f")
        if formula is None:
            continue
        reference = cell.get("r") or ""
        text = (formula.text or "").strip()
        kind = formula.get("t") or "normal"
        shared_index = formula.get("si")
        if kind != "shared":
            entries.append({"cell": reference, "formula": text, "kind": kind})
            continue
        if formula.get("ref") is not None and shared_index is not None:
            masters[shared_index] = reference
            entries.append({
                "cell": reference,
                "formula": text,
                "kind": "shared_master",
                "shared_index": shared_index,
                "shared_range": formula.get("ref"),
            })
            continue
        entries.append({
            "cell": reference,
            "formula": None,
            "kind": "shared_follower",
            "shared_index": shared_index,
            "shared_master_cell": masters.get(shared_index or ""),
            "note": "not established",
        })
    return entries


def _capture_defined_names(
    workbook: ElementTree.Element, sheet_names: list[str]
) -> list[dict[str, Any]]:
    """One entry per definition, scope kept, so same-spelled names do not collide."""
    entries: list[dict[str, Any]] = []
    for element in workbook.iterfind(f"{MAIN_NS}definedNames/{MAIN_NS}definedName"):
        name = element.get("name")
        if not name:
            continue
        raw_local = element.get("localSheetId")
        local_sheet_id = int(raw_local) if raw_local is not None and raw_local.isdigit() else None
        sheet = (
            sheet_names[local_sheet_id]
            if local_sheet_id is not None and local_sheet_id < len(sheet_names)
            else None
        )
        entries.append({
            "name": name,
            "reference": (element.text or "").strip(),
            "scope": "sheet" if local_sheet_id is not None else "workbook",
            "local_sheet_id": local_sheet_id,
            "sheet": sheet,
        })
    return entries


def _capture_chart(archive: zipfile.ZipFile, part: str) -> dict[str, Any]:
    root = _parse(archive, part)
    series = []
    for index, element in enumerate(root.iter(f"{CHART_NS}ser")):
        index_value = element.find(f"{CHART_NS}idx")
        entry = {
            "index": int(index_value.get("val")) if index_value is not None
            and (index_value.get("val") or "").lstrip("-").isdigit() else index,
            "name_ref": _reference(element, "tx"),
            "categories_ref": _reference(element, "cat"),
            "values_ref": _reference(element, "val"),
            "x_ref": _reference(element, "xVal"),
            "y_ref": _reference(element, "yVal"),
            "bubble_size_ref": _reference(element, "bubbleSize"),
        }
        entry["plotted_refs"] = [
            entry[key] for key in PLOTTED_KEYS if entry[key] is not None
        ]
        series.append(entry)
    return {"part": part, "series": series, "series_count": len(series)}


def _reference(series: ElementTree.Element, tag: str) -> str | None:
    holder = series.find(f"{CHART_NS}{tag}")
    if holder is None:
        return None
    formula = holder.find(f".//{CHART_NS}f")
    if formula is None or not (formula.text or "").strip():
        return None
    return formula.text.strip()


def _relationship_targets(archive: zipfile.ZipFile, names: set[str]) -> dict[str, str]:
    if WORKBOOK_RELS_PART not in names:
        return {}
    root = _parse(archive, WORKBOOK_RELS_PART)
    targets: dict[str, str] = {}
    for element in root.iterfind(f"{PKG_RELS_NS}Relationship"):
        identifier = element.get("Id")
        target = element.get("Target") or ""
        if not identifier or not target:
            continue
        targets[identifier] = _normalise_target(target)
    return targets


def _normalise_target(target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    if target.startswith("xl/"):
        return target
    return f"xl/{target}"


def _parse(archive: zipfile.ZipFile, part: str) -> ElementTree.Element:
    info = archive.getinfo(part)
    if info.file_size > READ_LIMIT_BYTES:
        raise ValueError(f"{part} is {info.file_size} bytes, over the {READ_LIMIT_BYTES} byte read limit")
    with archive.open(part) as handle:
        return ElementTree.parse(handle).getroot()  # noqa: S314 - package part, size limited above


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _corpus_relative(source: Path, corpus_root: str | Path | None) -> str | None:
    if corpus_root is None:
        return None
    try:
        return str(source.resolve().relative_to(Path(corpus_root).resolve()))
    except ValueError:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", help="workbook to read")
    parser.add_argument("--corpus-root", default=None,
                        help="corpus root, so the result carries a corpus-relative path")
    arguments = parser.parse_args(argv)
    result = capture_xlsx(arguments.path, corpus_root=arguments.corpus_root)
    json.dump(result, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
