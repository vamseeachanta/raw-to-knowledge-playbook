"""Capture docx body paragraphs and tables straight from the OOXML parts.

Why this lane exists
--------------------
The docx text lane of the format-coverage ledger names python-docx for
paragraphs and tables. This resource is the same lane with the Python standard
library only, so a gold case can score it with no third-party reader (issue
#33, the confidence programme). It states how it reads each construct, and
what it does not read, so the score measures a declared method.

Method
------
A docx file is a ZIP of XML parts (ECMA-376 Part 1, WordprocessingML; Part 2
OPC). Nothing here is inferred: every reported value is read from a part.

- Main part: the target of the ``officeDocument`` relationship in
  ``_rels/.rels``; ``word/document.xml`` when the package has no such
  relationship.
- Body order: the children of ``w:body`` in document order. A ``w:p`` is a
  paragraph, a ``w:tbl`` a table; a block-level content control (``w:sdt``) is
  read through its ``w:sdtContent``. Paragraphs are numbered from 1 over the
  body only; paragraphs inside table cells belong to their cell.
- Paragraph text: the ``w:t`` text of every run in order, runs joined with
  nothing between them; ``w:tab`` gives a tab character and ``w:br`` and
  ``w:cr`` a line feed. Text inside hyperlinks, smart tags, simple fields and
  inline content controls is kept.
- Tracked changes: read as accepted. Inserted text (``w:ins``) is kept and
  deleted text (``w:del``, ``w:delText``) is dropped; both are counted.
- Fields: the displayed result is kept; the field code (``w:instrText``) is
  dropped.
- Style: the paragraph's ``w:pStyle`` id as written (``Heading1``), not
  resolved through the styles part.
- Tables: each row's cells with the first grid column they occupy (numbered
  from 1, ``w:gridBefore`` and ``w:gridSpan`` counted) and their text (cell paragraphs joined with a
  line feed). A cell that continues a vertical merge (``w:vMerge`` without
  ``restart``) is part of the merged cell started by a ``restart`` cell above
  it (ECMA-376 Part 1, element ``vMerge``, "Vertically Merged Cell"). Its text
  is the restart cell's text, and ``merge_origin_row`` names that row
  (numbered from 1). The origin is the cell of the row above that starts in the
  same grid column with the same span, followed upwards through further
  continuation cells to a ``restart`` cell. When no such restart cell exists,
  or the span differs, the text is ``None`` (not established) and
  ``merge_origin_row`` is ``None``. Text in the continuation cell's own
  paragraphs is not read. Nested tables are counted per table and not read.

Provenance: the result carries the file sha256 and, when a corpus root is
given, the corpus-relative path. No absolute host path is ever emitted.

Still not captured by this lane (declared in every result, never silently
dropped): see ``KNOWN_LOSS``.

Usage
-----
``python3 docx_text_capture.py <document.docx> [--corpus-root $CORPUS_ROOT]``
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

__all__ = ["capture_docx", "CAPTURED", "KNOWN_LOSS", "LANE"]

LANE = "docx-text-tables"

CAPTURED = (
    "body paragraph text in document order, runs joined",
    "tabs and line breaks",
    "paragraph style id",
    "tracked changes read as accepted, with insertion and deletion counts",
    "displayed field results",
    "table cell text with grid column, column span and vertical merge state",
    "vertical-merge continuation cells read as the restart cell's text, with its row",
)

KNOWN_LOSS = (
    "embedded images and figures (counted as drawings, not read)",
    "text boxes and shape text",
    "text of a vertical-merge continuation cell with no restart cell of the same span above (not established)",
    "nested tables (counted, not read)",
    "headers, footers, footnotes, endnotes and comments",
    "list numbering labels",
    "equations",
    "embedded OLE objects",
    "deleted text of tracked changes",
    "field codes",
    "style names and text formatting",
)

DEFAULT_MAIN_PART = "word/document.xml"
OFFICE_DOCUMENT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

READ_LIMIT_BYTES = 64 << 20  # one part; a larger part is refused, not read

# Subtrees whose text is not part of the paragraph as read by this lane.
_SKIP = {f"{W}del", f"{W}moveFrom", f"{W}drawing", f"{W}pict", f"{W}object", f"{MC}AlternateContent",
         f"{W}pPr", f"{W}rPr", f"{W}instrText", f"{W}delInstrText", f"{W}footnoteReference",
         f"{W}endnoteReference", f"{W}commentReference"}
_DRAWINGS = {f"{W}drawing", f"{W}pict", f"{W}object", f"{MC}AlternateContent"}


def capture_docx(path: str | Path, corpus_root: str | Path | None = None) -> dict[str, Any]:
    """Read body paragraphs and tables from a docx file.

    Raises ValueError when the file is not an OOXML package or holds no
    document part. Never raises on a document that simply has no table.
    """
    source = Path(path)
    digest = _sha256_file(source)
    try:
        archive = zipfile.ZipFile(source)
    except zipfile.BadZipFile as error:
        raise ValueError(f"{source.name} is not an OOXML package (not a ZIP): {error}") from error
    with archive:
        names = set(archive.namelist())
        main_part = _main_part(archive, names)
        if main_part not in names:
            raise ValueError(f"{source.name} holds no {main_part} document part; it is not a document")
        body = _parse(archive, main_part).find(f"{W}body")
    counts = {"paragraphs": 0, "tables": 0, "insertions": 0, "deletions": 0, "drawings": 0}
    paragraphs: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    if body is not None:
        for element in _blocks(body):
            if element.tag == f"{W}p":
                paragraphs.append({"index": len(paragraphs) + 1, "style": _style(element),
                                   "text": _paragraph_text(element, counts)})
            elif element.tag == f"{W}tbl":
                tables.append(_table(element, len(tables) + 1, counts))
    counts["paragraphs"] = len(paragraphs)
    counts["tables"] = len(tables)
    return {
        "source": {
            "name": source.name,
            "sha256": digest,
            "corpus_relative_path": _corpus_relative(source, corpus_root),
        },
        "main_part": main_part,
        "paragraphs": paragraphs,
        "tables": tables,
        "counts": counts,
        "coverage": {
            "lane": LANE,
            "captured": list(CAPTURED),
            "known_loss": list(KNOWN_LOSS),
            "completeness": "partial",
        },
    }


def _blocks(container: ElementTree.Element):
    for element in container:
        if element.tag in (f"{W}p", f"{W}tbl"):
            yield element
        elif element.tag == f"{W}sdt":
            content = element.find(f"{W}sdtContent")
            if content is not None:
                yield from _blocks(content)


def _style(paragraph: ElementTree.Element) -> str | None:
    style = paragraph.find(f"{W}pPr/{W}pStyle")
    return style.get(f"{W}val") if style is not None else None


def _paragraph_text(paragraph: ElementTree.Element, counts: dict[str, int]) -> str:
    parts: list[str] = []

    def walk(element: ElementTree.Element) -> None:
        for child in element:
            tag = child.tag
            if tag == f"{W}del":
                counts["deletions"] += 1
            if tag in _DRAWINGS:
                counts["drawings"] += 1
            if tag in _SKIP:
                continue
            if tag == f"{W}ins":
                counts["insertions"] += 1
            if tag == f"{W}t":
                parts.append(child.text or "")
            elif tag == f"{W}tab":
                parts.append("\t")
            elif tag in (f"{W}br", f"{W}cr"):
                parts.append("\n")
            else:
                walk(child)

    walk(paragraph)
    return "".join(parts)


def _table(table: ElementTree.Element, index: int, counts: dict[str, int]) -> dict[str, Any]:
    rows: list[list[dict[str, Any]]] = []
    nested = 0
    for row in table.iterfind(f"{W}tr"):
        cells: list[dict[str, Any]] = []
        before = row.find(f"{W}trPr/{W}gridBefore")
        column = 1 + (int(before.get(f"{W}val") or 0) if before is not None else 0)
        for cell in _cells(row):
            properties = cell.find(f"{W}tcPr")
            span_element = properties.find(f"{W}gridSpan") if properties is not None else None
            span = int(span_element.get(f"{W}val") or 1) if span_element is not None else 1
            merge_element = properties.find(f"{W}vMerge") if properties is not None else None
            merge = None
            if merge_element is not None:
                merge = "restart" if merge_element.get(f"{W}val") == "restart" else "continue"
            nested += sum(1 for _ in cell.iter(f"{W}tbl"))
            if merge == "continue":
                origin = _merge_origin(rows, column, span)
                cells.append({"grid_column": column, "grid_span": span,
                              "text": origin[1] if origin else None, "merge": merge,
                              "merge_origin_row": origin[0] if origin else None})
            else:
                text = "\n".join(_paragraph_text(p, counts) for p in _blocks(cell) if p.tag == f"{W}p")
                cells.append({"grid_column": column, "grid_span": span, "text": text, "merge": merge})
            column += max(span, 1)
        rows.append(cells)
    return {"index": index, "rows": rows, "nested_tables": nested}


def _merge_origin(rows: list[list[dict[str, Any]]], column: int, span: int) -> tuple[int, str | None] | None:
    """Row number (from 1) and text of the restart cell a continuation cell joins.

    The cell above must start in the same grid column with the same span. A
    continuation cell above already carries its own origin; a restart cell is
    the origin. Anything else starts no merge group: ``None``.
    """
    if not rows:
        return None
    above = next((cell for cell in rows[-1] if cell["grid_column"] == column), None)
    if above is None or above["grid_span"] != span:
        return None
    if above["merge"] == "restart":
        return len(rows), above["text"]
    if above["merge"] == "continue" and above.get("merge_origin_row") is not None:
        return above["merge_origin_row"], above["text"]
    return None


def _cells(row: ElementTree.Element):
    for element in row:
        if element.tag == f"{W}tc":
            yield element
        elif element.tag == f"{W}sdt":
            content = element.find(f"{W}sdtContent")
            if content is not None:
                yield from _cells(content)


def _main_part(archive: zipfile.ZipFile, names: set[str]) -> str:
    if "_rels/.rels" in names:
        for element in _parse(archive, "_rels/.rels").iterfind(f"{PKG}Relationship"):
            if element.get("Type") == OFFICE_DOCUMENT and element.get("TargetMode") != "External":
                target = element.get("Target") or ""
                return posixpath.normpath(target.lstrip("/"))
    return DEFAULT_MAIN_PART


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
    parser.add_argument("path", help="document to read")
    parser.add_argument("--corpus-root", default=None,
                        help="corpus root, so the result carries a corpus-relative path")
    arguments = parser.parse_args(argv)
    result = capture_docx(arguments.path, corpus_root=arguments.corpus_root)
    json.dump(result, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
