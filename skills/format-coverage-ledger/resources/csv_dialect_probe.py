"""CSV/delimited dialect and row-integrity probe for ACE wave 2."""
from __future__ import annotations

import argparse
import codecs
import csv
import hashlib
import io
import json
from pathlib import Path
from typing import Any


COMMON_DELIMITERS = [",", ";", "\t", "|"]
CHUNK_BYTES = 1 << 20
SAMPLE_CHARS = 1 << 16
# UTF-32 comes first: its little-endian mark starts with the UTF-16 one.
BYTE_ORDER_MARKS = [
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
]


def probe_csv(path: str | Path) -> dict[str, Any]:
    """Check every row. Rows are streamed, so memory does not grow with the cell contents."""
    source = Path(path)
    digest, encoding, encoding_basis = _scan_bytes(source)
    with source.open(encoding=encoding, newline="") as handle:
        sample = handle.read(SAMPLE_CHARS)
        delimiter = _detect_delimiter(sample)
        handle.seek(0)
        header: list[str] = []
        field_counts: list[int] = []
        ragged_rows: list[dict[str, int]] = []
        has_value: list[bool] = []
        all_numeric: list[bool] = []
        for index, row in enumerate(csv.reader(handle, delimiter=delimiter)):
            field_counts.append(len(row))
            if index == 0:
                header = row
                has_value = [False] * len(header)
                all_numeric = [True] * len(header)
                continue
            if len(row) != len(header):
                ragged_rows.append(
                    {"row_number": index + 1, "field_count": len(row), "expected_field_count": len(header)}
                )
            for column, value in enumerate(row[: len(header)]):
                if value != "":
                    has_value[column] = True
                    if all_numeric[column] and not _is_number(value):
                        all_numeric[column] = False
    return {
        "path": source.name,
        "delimiter": delimiter,
        "quotechar": '"',
        "encoding": encoding,
        "encoding_basis": encoding_basis,
        "line_ending": _line_ending(sample),
        "header": header,
        "row_count": max(0, len(field_counts) - 1),
        "expected_field_count": len(header),
        "field_counts": field_counts,
        "ragged_rows": ragged_rows,
        "content_digest": digest,
        "numeric_columns": [name for i, name in enumerate(header) if has_value[i] and all_numeric[i]],
    }


def _scan_bytes(source: Path) -> tuple[str, str, str]:
    """Return the SHA-256, the encoding, and how the encoding was decided."""
    digest = hashlib.sha256()
    decoder = codecs.getincrementaldecoder("utf-8")()
    valid_utf8 = True
    head = b""
    with source.open("rb") as handle:
        while chunk := handle.read(CHUNK_BYTES):
            head = head or chunk
            digest.update(chunk)
            if valid_utf8:
                try:
                    decoder.decode(chunk)
                except UnicodeDecodeError:
                    valid_utf8 = False
    if valid_utf8:
        try:
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            valid_utf8 = False
    for mark, encoding in BYTE_ORDER_MARKS:
        if head.startswith(mark):
            return digest.hexdigest(), encoding, "byte-order mark"
    # Latin text stored as UTF-16 has a NUL in every second byte: odd places when little-endian.
    nul_even, nul_odd = head[0::2].count(0), head[1::2].count(0)
    if max(nul_even, nul_odd) > len(head) // 5:
        return digest.hexdigest(), "utf-16-le" if nul_odd > nul_even else "utf-16-be", "NUL pattern"
    if valid_utf8:
        return digest.hexdigest(), "utf-8", "whole file is valid UTF-8"
    # Latin-1 accepts every byte, so this never fails, but it is a guess a person must confirm.
    return digest.hexdigest(), "latin-1", "assumed: not valid UTF-8"


def validate_convention_sidecar(probe: dict[str, Any], sidecar: dict[str, Any] | None) -> list[str]:
    if not probe.get("numeric_columns"):
        return []
    if not isinstance(sidecar, dict):
        return ["convention sidecar is required for numeric delimited data"]
    errors: list[str] = []
    for field in ["units", "sign_conventions", "coordinate_frames", "producer"]:
        if field not in sidecar:
            errors.append(f"convention sidecar missing {field}")
    for column in probe["numeric_columns"]:
        for field in ["units", "sign_conventions", "coordinate_frames"]:
            values = sidecar.get(field, {})
            if not isinstance(values, dict) or column not in values:
                errors.append(f"convention sidecar missing {field}.{column}")
    return errors


def _detect_delimiter(text: str) -> str:
    sample = "".join(io.StringIO(text, newline="").readlines()[:10])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters="".join(COMMON_DELIMITERS))
        if dialect.delimiter in COMMON_DELIMITERS:
            return dialect.delimiter
    except csv.Error:
        pass
    scores = {delimiter: _delimiter_score(sample, delimiter) for delimiter in COMMON_DELIMITERS}
    return max(scores, key=scores.get)


def _delimiter_score(text: str, delimiter: str) -> tuple[int, int, int]:
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    widths = [len(row) for row in rows if row]
    if not widths:
        return (0, 0, 0)
    width_counts = {width: widths.count(width) for width in set(widths)}
    dominant_width = max(width_counts, key=width_counts.get)
    multi_column_rows = sum(1 for width in widths if width > 1)
    return (multi_column_rows, width_counts[dominant_width], dominant_width)


def _line_ending(text: str) -> str:
    if "\r\n" in text:
        return "CRLF"
    if "\r" in text:
        return "CR"
    return "LF"


def _is_number(value: str) -> bool:
    try:
        float(value)
    except ValueError:
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    print(json.dumps(probe_csv(args.path), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
