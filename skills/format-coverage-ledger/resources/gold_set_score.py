"""Score a lane's extraction against a hand-verified gold case (issue #33).

Why this exists
---------------
The verify loop checks fidelity: the extract matches the source binary. It does
not check correctness against an answer a person wrote down independently. This
scorer turns a gold case (expected values written by hand) and a lane's output
into a repeatable number per lane: value precision and value recall.

Definitions
-----------
Each item is one value at one key; the xlsx formula lane keys an item by sheet
name and cell reference and its value is the formula text (exact string match,
no normalisation). For a gold case with ``E`` expected items and a lane output:

- ``matched``: keys present in both with the same value.
- ``wrong_value``: keys present in both with different values.
- ``abstained``: keys the lane reports with value ``None`` (its own
  ``not established``). An abstention is not a wrong answer, so it is left out
  of the precision denominator; it is still a miss for recall.
- ``extra``: keys the lane states that the gold case does not hold.
- ``missing``: expected keys the lane does not report at all.

``precision = matched / (matched + wrong_value + extra)`` and
``recall = matched / E``. A zero denominator gives ``None`` with a note, never 0
or 1. Duplicate keys, and values that are neither text nor ``None``, are refused.

The pptx diagram, chart and notes lane keys an item by slide number, kind and
key, with text values: a connector (key: its name) is ``start -> end`` by the
names of the shapes its ends are glued to, or ``None`` when either end is not
glued; a chart point (key: ``chart/series/category``) is the cached value as
published; a notes paragraph (key: its number from 1) is its text, runs joined.

The msg attachment-harvest lane keys an item by attachment and field. The
attachment key is its position path in storage order (``3.1`` is the first
attachment of the embedded message at position 3); the fields are ``name``,
``method``, ``next_lane``, and for an attachment that is not an embedded
message ``size`` (decimal text) and ``sha256``. The lane's own
``not established`` text is an abstention, the same as ``None``.

The docx text and table lane keys an item by kind and key: a body paragraph
(kind ``paragraph``, key its number from 1) is its text; a table cell (kind
``cell``, key ``t<table>/r<row>/c<grid column>``, numbered from 1, a spanning
cell keyed by its first grid column) is its text. A cell continuing a vertical
merge has no text of its own and is an abstention.

The pdf text-layer lane keys an item by page and line, both numbered from 1,
lines in content-stream order; the value is the line's text. A line the lane
cannot decode (a composite font without a ToUnicode CMap) is an abstention; a
page it cannot read gives no items.

Usage
-----
``python3 gold_set_score.py --gold expected.json --xlsx workbook.xlsx`` runs the
xlsx formula lane on the workbook, ``--pptx deck.pptx`` runs the pptx lane on a
deck, ``--msg message.msg`` runs the msg lane on a message and
``--docx document.docx`` runs the docx lane on a document and ``--pdf file.pdf``
runs the pdf text-layer lane on a pdf; each prints the
score as JSON. Standard library only. The output
names the source file by sha256, never by host path.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

__all__ = ["docx_items", "msg_items", "pdf_items", "pptx_items", "score_docx_case", "score_items", "score_msg_case",
           "score_pdf_case", "score_pptx_case", "score_xlsx_formula_case", "xlsx_formula_items"]

KEY_FIELDS = ("sheet", "cell")
PPTX_KEY_FIELDS = ("slide", "kind", "key")
MSG_KEY_FIELDS = ("attachment", "field")
DOCX_KEY_FIELDS = ("kind", "key")
PDF_KEY_FIELDS = ("page", "line")
NOT_ESTABLISHED = "not established"


def score_items(
    expected: list[dict[str, Any]],
    actual: list[dict[str, Any]],
    key_fields: tuple[str, ...] = KEY_FIELDS,
) -> dict[str, Any]:
    """Compare expected and actual items and return counts, lists and rates."""
    gold = _index(expected, key_fields, "expected")
    found = _index(actual, key_fields, "actual")
    matched: list[list[str]] = []
    wrong: list[dict[str, Any]] = []
    abstained: list[list[str]] = []
    extra: list[list[str]] = []
    for key, value in found.items():
        if value is None:
            abstained.append(list(key))
        elif key not in gold:
            extra.append(list(key))
        elif gold[key] == value:
            matched.append(list(key))
        else:
            wrong.append({"key": list(key), "expected": gold[key], "actual": value})
    missing = [list(key) for key in gold if key not in found]
    stated = len(matched) + len(wrong) + len(extra)
    notes: dict[str, str] = {}
    precision = _rate(len(matched), stated, "precision", "the lane stated no value", notes)
    recall = _rate(len(matched), len(gold), "recall", "the gold case holds no item", notes)
    return {
        "expected_count": len(gold),
        "actual_count": len(found),
        "matched": len(matched),
        "wrong_value": wrong,
        "abstained": abstained,
        "extra": extra,
        "missing": missing,
        "precision": precision,
        "recall": recall,
        "notes": notes,
    }


def xlsx_formula_items(capture: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten an ``xlsx_formula_capture`` result into scorer items."""
    return [
        {"sheet": sheet["name"], "cell": entry["cell"], "value": entry["formula"]}
        for sheet in capture["sheets"]
        for entry in sheet["formulas"]
    ]


def score_xlsx_formula_case(gold: dict[str, Any], workbook: str | Path) -> dict[str, Any]:
    """Run the xlsx formula lane on ``workbook`` and score it against ``gold``."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from xlsx_formula_capture import LANE, capture_xlsx

    if gold.get("lane") != LANE:
        raise ValueError(f"gold case lane {gold.get('lane')!r} is not {LANE!r}")
    capture = capture_xlsx(workbook)
    result = score_items(gold["items"], xlsx_formula_items(capture))
    return {
        "case_id": gold.get("case_id"),
        "lane": LANE,
        "workbook_sha256": capture["source"]["sha256"],
        **result,
    }


def pptx_items(capture: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten a ``pptx_diagram_capture`` result into scorer items.

    A slide whose part is missing has no lists and gives no items. A series
    without a cached name is named ``series <index>``; a point without a cached
    category is named ``point <position>``.
    """
    items: list[dict[str, Any]] = []
    for slide in capture["slides"]:
        number = str(slide["number"])
        for connector in slide.get("connectors", []):
            ends = [connector.get(end) for end in ("start", "end")]
            names = [end.get("shape_name") if isinstance(end, dict) else None for end in ends]
            value = None if None in names else f"{names[0]} -> {names[1]}"
            items.append({"slide": number, "kind": "connector", "key": connector["name"], "value": value})
        for chart in slide.get("charts", []):
            for series in chart.get("series", []):
                label = series["name_cache"][0] if series["name_cache"] else f"series {series['index']}"
                categories = series["categories_cache"]
                for position, value in enumerate(series["values_cache"]):
                    category = categories[position] if position < len(categories) else f"point {position}"
                    items.append({"slide": number, "kind": "chart",
                                  "key": f"{chart['name']}/{label}/{category}", "value": value})
        notes = slide.get("notes") or {}
        for position, text in enumerate(notes.get("paragraphs", []), start=1):
            items.append({"slide": number, "kind": "notes", "key": str(position), "value": text})
    return items


def score_pptx_case(gold: dict[str, Any], deck: str | Path) -> dict[str, Any]:
    """Run the pptx diagram, chart and notes lane on ``deck`` and score it against ``gold``."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pptx_diagram_capture import LANE, capture_pptx

    if gold.get("lane") != LANE:
        raise ValueError(f"gold case lane {gold.get('lane')!r} is not {LANE!r}")
    capture = capture_pptx(deck)
    result = score_items(gold["items"], pptx_items(capture), PPTX_KEY_FIELDS)
    return {
        "case_id": gold.get("case_id"),
        "lane": LANE,
        "deck_sha256": capture["source"]["sha256"],
        **result,
    }


def msg_items(capture: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten a ``msg_attachment_harvest`` result into scorer items."""
    items: list[dict[str, Any]] = []

    def walk(attachments: list[dict[str, Any]], prefix: str) -> None:
        for position, record in enumerate(attachments, start=1):
            path = f"{prefix}{position}"
            fields = ["name", "method", "next_lane"]
            if record.get("method") != "embedded-message":
                fields += ["size", "sha256"]
            for field in fields:
                value = record.get(field)
                if value == NOT_ESTABLISHED:
                    value = None
                elif value is not None:
                    value = str(value)
                items.append({"attachment": path, "field": field, "value": value})
            walk(record.get("attachments", []), f"{path}.")

    walk(capture["attachments"], "")
    return items


def score_msg_case(gold: dict[str, Any], message: str | Path) -> dict[str, Any]:
    """Run the msg attachment-harvest lane on ``message`` and score it against ``gold``."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from msg_attachment_harvest import LANE, harvest_msg

    if gold.get("lane") != LANE:
        raise ValueError(f"gold case lane {gold.get('lane')!r} is not {LANE!r}")
    capture = harvest_msg(message)
    result = score_items(gold["items"], msg_items(capture), MSG_KEY_FIELDS)
    return {
        "case_id": gold.get("case_id"),
        "lane": LANE,
        "message_sha256": capture["source"]["sha256"],
        **result,
    }


def docx_items(capture: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten a ``docx_text_capture`` result into scorer items."""
    items: list[dict[str, Any]] = [
        {"kind": "paragraph", "key": str(paragraph["index"]), "value": paragraph["text"]}
        for paragraph in capture["paragraphs"]
    ]
    for table in capture["tables"]:
        for row_number, row in enumerate(table["rows"], start=1):
            for cell in row:
                key = f"t{table['index']}/r{row_number}/c{cell['grid_column']}"
                items.append({"kind": "cell", "key": key, "value": cell["text"]})
    return items


def score_docx_case(gold: dict[str, Any], document: str | Path) -> dict[str, Any]:
    """Run the docx text and table lane on ``document`` and score it against ``gold``."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from docx_text_capture import LANE, capture_docx

    if gold.get("lane") != LANE:
        raise ValueError(f"gold case lane {gold.get('lane')!r} is not {LANE!r}")
    capture = capture_docx(document)
    result = score_items(gold["items"], docx_items(capture), DOCX_KEY_FIELDS)
    return {
        "case_id": gold.get("case_id"),
        "lane": LANE,
        "document_sha256": capture["source"]["sha256"],
        **result,
    }


def pdf_items(capture: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten a ``pdf_text_capture`` result into scorer items."""
    return [
        {"page": str(page["number"]), "line": str(line["number"]), "value": line["text"]}
        for page in capture["pages"]
        for line in page["lines"]
    ]


def score_pdf_case(gold: dict[str, Any], pdf: str | Path) -> dict[str, Any]:
    """Run the pdf text-layer lane on ``pdf`` and score it against ``gold``."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pdf_text_capture import LANE, capture_pdf

    if gold.get("lane") != LANE:
        raise ValueError(f"gold case lane {gold.get('lane')!r} is not {LANE!r}")
    capture = capture_pdf(pdf)
    result = score_items(gold["items"], pdf_items(capture), PDF_KEY_FIELDS)
    return {
        "case_id": gold.get("case_id"),
        "lane": LANE,
        "pdf_sha256": capture["source"]["sha256"],
        **result,
    }


def _index(
    items: list[dict[str, Any]], key_fields: tuple[str, ...], side: str
) -> dict[tuple[str, ...], str | None]:
    index: dict[tuple[str, ...], str | None] = {}
    for entry in items:
        key = tuple(str(entry[field]) for field in key_fields)
        value = entry.get("value")
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{side} value at {list(key)} is {type(value).__name__}, not text or None")
        if key in index:
            raise ValueError(f"{side} items hold key {list(key)} more than once")
        index[key] = value
    return index


def _rate(numerator: int, denominator: int, name: str, reason: str, notes: dict[str, str]) -> float | None:
    if denominator == 0:
        notes[name] = f"not established: {reason}"
        return None
    return numerator / denominator


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gold", required=True, help="gold case JSON with an items list")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--xlsx", help="workbook to run the xlsx formula lane on")
    source.add_argument("--pptx", help="deck to run the pptx diagram, chart and notes lane on")
    source.add_argument("--msg", help="message to run the msg attachment-harvest lane on")
    source.add_argument("--docx", help="document to run the docx text and table lane on")
    source.add_argument("--pdf", help="pdf to run the pdf text-layer lane on")
    args = parser.parse_args(argv)
    gold = json.loads(Path(args.gold).read_text(encoding="utf-8"))
    if args.xlsx:
        result = score_xlsx_formula_case(gold, args.xlsx)
    elif args.pptx:
        result = score_pptx_case(gold, args.pptx)
    elif args.msg:
        result = score_msg_case(gold, args.msg)
    elif args.docx:
        result = score_docx_case(gold, args.docx)
    else:
        result = score_pdf_case(gold, args.pdf)
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
