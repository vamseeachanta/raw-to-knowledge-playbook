"""Capture the text layer of a pdf, line by line, with the standard library only.

Why this lane exists
--------------------
The pdf row of the format-coverage ledger names the text layer and nothing
else. This resource reads that layer with the Python standard library only, so
a gold case can score it with no third-party reader (issue #33, the confidence
programme). It states how it reads each construct, and what it does not read,
so the score measures a declared method.

Method
------
Nothing here is inferred from rendering: every value is read from the file's
objects (ISO 32000-1:2008, the PDF 1.7 specification, clause numbers only).

- Objects: each ``N G obj ... endobj`` is parsed in file order (7.3), and a
  stream payload or string is skipped, so document text cannot pose as an
  object; a later definition of the same object number replaces an earlier one, as an
  incremental update does. A stream's length is its ``/Length`` entry, direct
  or by reference (7.3.8). Objects inside compressed object streams
  (``/Type /ObjStm``, 7.5.7) are not read; a file that needs them is refused.
- Pages: from the ``/Type /Catalog`` object through ``/Pages`` and ``/Kids`` in
  order (7.7.3); a page inherits ``/Resources`` from its parents.
- Content: the page's ``/Contents`` stream, or the array of streams joined
  with a line feed (7.8.2). A stream with no filter or ``/FlateDecode`` is
  read; any other filter leaves the page's text not established.
- Text: inside ``BT``/``ET``, the show operators ``Tj``, ``TJ``, ``'`` and
  ``"`` give text (9.4.3). A new line starts at ``T*``, ``'`` and ``"``, at
  ``Td`` or ``TD`` with a non-zero vertical offset, at ``Tm`` when the vertical
  position changes, and at each ``BT``. In a ``TJ`` array a number of -250 or
  less (thousandths of text space) is read as a word space; other numbers are
  kerning and give nothing. Lines are numbered from 1 per page in content
  order, not in reading order on the page.
- Font state: ``Tf`` selects the font; ``q`` saves it and ``Q`` restores it
  with the rest of the graphics state (8.4.2, 9.3.1).
- Decoding: a font with a ``/ToUnicode`` CMap is decoded through its
  ``bfchar`` and ``bfrange`` entries (9.10.3). A simple font without one that
  is not Type 3, with ``/WinAnsiEncoding`` or no ``/Encoding``, is decoded as
  Windows-1252 (the standard 14 fonts' StandardEncoding differs from it only
  outside printable ASCII). Any other font without ``/ToUnicode`` (a composite
  font, a Type 3 font, ``/MacRomanEncoding``, a ``/Differences`` encoding), or
  any code the CMap does not map, gives the line's text ``None`` (not
  established): codes are not characters until a mapping says so.

Provenance: the result carries the file sha256 and, when a corpus root is
given, the corpus-relative path. No absolute host path is ever emitted.

Still not captured by this lane (declared in every result, never silently
dropped): see ``KNOWN_LOSS``.

Usage
-----
``python3 pdf_text_capture.py <file.pdf> [--corpus-root $CORPUS_ROOT]`` prints
the capture as JSON on stdout. Python 3 standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zlib
from pathlib import Path
from typing import Any

__all__ = ["capture_pdf", "CAPTURED", "KNOWN_LOSS", "LANE"]

LANE = "pdf-text-layer"

CAPTURED = (
    "text shown by Tj, TJ, ' and \" inside BT/ET, per page, line by line in content order",
    "word spaces from TJ adjustments of -250 or less",
    "ToUnicode CMap decoding (bfchar and bfrange)",
    "WinAnsi or unspecified simple-font encoding as Windows-1252",
    "uncompressed and FlateDecode content streams",
)

KNOWN_LOSS = (
    "images, figures and scanned regions (no OCR or vision pass)",
    "text of a font without a ToUnicode CMap other than a WinAnsi or unspecified simple font (not established)",
    "reading order on the page (lines are in content-stream order)",
    "text in form XObjects, annotations and form fields",
    "MacRoman, Differences and font-specific built-in encodings without ToUnicode (not established)",
    "objects in compressed object streams (file refused)",
    "content streams with filters other than FlateDecode (page not established)",
)

READ_LIMIT_BYTES = 64 * 1024 * 1024
WORD_SPACE_ADJUSTMENT = -250.0

_DELIMITERS = b"()<>[]{}/%"
_WHITESPACE = b" \t\r\n\f\x00"
_OBJ_RE = re.compile(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b")


class _Ref:
    __slots__ = ("number",)

    def __init__(self, number: int) -> None:
        self.number = number

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Ref) and other.number == self.number

    def __hash__(self) -> int:
        return hash(self.number)


class _Name(str):
    """A PDF name, kept apart from a string."""


class _Op(str):
    """A content-stream operator or bare keyword."""


def capture_pdf(path: str | Path, corpus_root: str | Path | None = None) -> dict[str, Any]:
    """Read the text layer of every page of a pdf.

    Raises ValueError when the file is not a pdf, has no catalog or page tree,
    or keeps its objects in compressed object streams.
    """
    source = Path(path)
    if source.stat().st_size > READ_LIMIT_BYTES:
        raise ValueError(f"{source.name} is over the {READ_LIMIT_BYTES} byte read limit")
    data = source.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if not data.startswith(b"%PDF-"):
        raise ValueError(f"{source.name} is not a pdf (no %PDF- header)")
    objects = _objects(data)
    if any(isinstance(o, tuple) and o[0].get("Type") == "ObjStm" for o in objects.values()):
        raise ValueError(f"{source.name} keeps objects in compressed object streams, which this lane does not read")
    catalog = next((o for o in objects.values() if isinstance(o, dict) and o.get("Type") == "Catalog"), None)
    if catalog is None:
        raise ValueError(f"{source.name} has no /Type /Catalog object")
    pages: list[dict[str, Any]] = []
    counts = {"pages": 0, "lines": 0, "lines_not_established": 0, "images": 0}
    for page, resources in _pages(objects, _get(objects, catalog.get("Pages")), None, set()):
        record = _page(objects, page, resources, len(pages) + 1, counts)
        pages.append(record)
    counts["pages"] = len(pages)
    return {
        "source": {
            "name": source.name,
            "sha256": digest,
            "corpus_relative_path": _corpus_relative(source, corpus_root),
        },
        "pages": pages,
        "counts": counts,
        "coverage": {
            "lane": LANE,
            "captured": list(CAPTURED),
            "known_loss": list(KNOWN_LOSS),
            "completeness": "partial",
        },
    }


# --- object layer ---------------------------------------------------------------------------------

def _objects(data: bytes) -> dict[int, Any]:
    """Parse objects in file order; stream payloads and strings are skipped, never searched."""
    objects: dict[int, Any] = {}
    pending: list[tuple[int, dict, int, int]] = []
    position = 0
    while True:
        match = _OBJ_RE.search(data, position)
        if match is None:
            break
        number = int(match.group(1))
        lexer = _Lexer(data, match.end())
        try:
            value = lexer.value()
        except ValueError:
            position = match.end()
            continue
        position = lexer.i
        if isinstance(value, dict):
            after = lexer.skip_space()
            if data.startswith(b"stream", after):
                start = after + len(b"stream")
                if data.startswith(b"\r\n", start):
                    start += 2
                elif data[start:start + 1] in (b"\n", b"\r"):
                    start += 1
                length = value.get("Length")
                if not isinstance(length, int) or isinstance(length, bool) or length < 0:
                    end = data.find(b"endstream", start)
                    length = (len(data) if end < 0 else end) - start
                pending.append((number, value, start, length))
                end_obj = data.find(b"endobj", start + length)
                position = len(data) if end_obj < 0 else end_obj + len(b"endobj")
                continue
        objects[number] = value
    for number, dictionary, start, length in pending:
        declared = _get(objects, dictionary.get("Length"))
        if isinstance(declared, int) and not isinstance(declared, bool) and declared >= 0:
            length = declared
        objects[number] = (dictionary, data[start:start + length])
    return objects


def _get(objects: dict[int, Any], value: Any) -> Any:
    seen = 0
    while isinstance(value, _Ref) and seen < 32:
        value = objects.get(value.number)
        seen += 1
    return value


def _dict(objects: dict[int, Any], value: Any) -> dict:
    value = _get(objects, value)
    if isinstance(value, tuple):
        value = value[0]
    return value if isinstance(value, dict) else {}


def _pages(objects, node, inherited, seen):
    if isinstance(node, tuple):
        node = node[0]
    if not isinstance(node, dict) or id(node) in seen:
        return
    seen.add(id(node))
    resources = node.get("Resources", inherited)
    if node.get("Type") == "Pages" or "Kids" in node:
        for kid in _get(objects, node.get("Kids")) or []:
            yield from _pages(objects, _get(objects, kid), resources, seen)
    else:
        yield node, resources


def _stream_bytes(objects, value) -> bytes | None:
    value = _get(objects, value)
    if not isinstance(value, tuple):
        return None
    dictionary, raw = value
    filters = _get(objects, dictionary.get("Filter"))
    if isinstance(filters, list):
        filters = [_get(objects, f) for f in filters]
    elif filters is None:
        filters = []
    else:
        filters = [filters]
    for name in filters:
        if name != "FlateDecode":
            return None
        try:
            raw = zlib.decompress(raw)
        except zlib.error:
            return None
    return raw


# --- page layer -----------------------------------------------------------------------------------

def _page(objects, page, resources, number, counts) -> dict[str, Any]:
    contents = _get(objects, page.get("Contents"))
    parts = contents if isinstance(contents, list) else ([] if contents is None else [page.get("Contents")])
    streams = [_stream_bytes(objects, part) for part in parts]
    resources = _dict(objects, resources)
    xobjects = _dict(objects, resources.get("XObject"))
    images = sum(1 for x in xobjects.values() if _dict(objects, x).get("Subtype") == "Image")
    counts["images"] += images
    if any(s is None for s in streams):
        return {"number": number, "status": "not established", "lines": [], "images": images,
                "reason": "a content stream has a filter other than FlateDecode or does not decompress"}
    fonts = {name: _Font(objects, _dict(objects, ref)) for name, ref in _dict(objects, resources.get("Font")).items()}
    lines = _text_lines(b"\n".join(streams), fonts)
    records = [{"number": i, "text": text} for i, text in enumerate(lines, start=1)]
    counts["lines"] += len(records)
    counts["lines_not_established"] += sum(1 for r in records if r["text"] is None)
    return {"number": number, "status": "read", "lines": records, "images": images}


class _Font:
    def __init__(self, objects, font: dict) -> None:
        self.composite = font.get("Subtype") == "Type0"
        encoding = _get(objects, font.get("Encoding"))
        # Windows-1252 is used only for a non-Type3 simple font whose encoding is
        # WinAnsiEncoding or unspecified; any other encoding is not read.
        self.cp1252 = (not self.composite and font.get("Subtype") != "Type3"
                       and (encoding is None or encoding == "WinAnsiEncoding"))
        self.cmap: dict[bytes, str] | None = None
        self.code_lengths: set[int] = set()
        cmap_bytes = _stream_bytes(objects, font.get("ToUnicode")) if "ToUnicode" in font else None
        if cmap_bytes is not None:
            self.cmap = _parse_cmap(cmap_bytes)
            self.code_lengths = {len(code) for code in self.cmap} or {1}

    def decode(self, raw: bytes) -> str | None:
        if self.cmap is not None:
            out, i = [], 0
            lengths = sorted(self.code_lengths, reverse=True)
            while i < len(raw):
                for size in lengths:
                    piece = raw[i:i + size]
                    if len(piece) == size and piece in self.cmap:
                        out.append(self.cmap[piece])
                        i += size
                        break
                else:
                    return None
            return "".join(out)
        if not self.cp1252:
            return None
        return raw.decode("cp1252", errors="replace")


def _parse_cmap(data: bytes) -> dict[bytes, str]:
    mapping: dict[bytes, str] = {}
    tokens = list(_Lexer(data, 0).tokens())
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token == _Op("beginbfchar"):
            i += 1
            while i + 1 < len(tokens) and tokens[i] != _Op("endbfchar"):
                src, dst = tokens[i], tokens[i + 1]
                if isinstance(src, bytes) and isinstance(dst, bytes):
                    mapping[src] = dst.decode("utf-16-be", errors="replace")
                i += 2
        elif token == _Op("beginbfrange"):
            i += 1
            while i + 2 < len(tokens) and tokens[i] != _Op("endbfrange"):
                low, high, dst = tokens[i], tokens[i + 1], tokens[i + 2]
                if isinstance(low, bytes) and isinstance(high, bytes):
                    lo, hi = int.from_bytes(low, "big"), int.from_bytes(high, "big")
                    for offset, code in enumerate(range(lo, min(hi, lo + 65535) + 1)):
                        key = code.to_bytes(len(low), "big")
                        if isinstance(dst, list):
                            if offset < len(dst) and isinstance(dst[offset], bytes):
                                mapping[key] = dst[offset].decode("utf-16-be", errors="replace")
                        elif isinstance(dst, bytes) and dst:
                            base = int.from_bytes(dst, "big") + offset
                            mapping[key] = base.to_bytes(len(dst), "big").decode("utf-16-be", errors="replace")
                i += 3
        i += 1
    return mapping


def _text_lines(content: bytes, fonts: dict[str, _Font]) -> list[str | None]:
    lines: list[list[str | None]] = []
    current: list[str | None] | None = None
    font: _Font | None = None
    operands: list[Any] = []
    y: float | None = None
    saved_fonts: list[_Font | None] = []

    def new_line() -> list[str | None]:
        lines.append([])
        return lines[-1]

    def show(raw: Any) -> None:
        nonlocal current
        if current is None:
            current = new_line()
        if isinstance(raw, bytes):
            current.append(font.decode(raw) if font is not None else None)
        elif isinstance(raw, list):
            for element in raw:
                if isinstance(element, bytes):
                    current.append(font.decode(element) if font is not None else None)
                elif isinstance(element, (int, float)) and element <= WORD_SPACE_ADJUSTMENT:
                    current.append(" ")

    for token in _Lexer(content, 0).tokens():
        if not isinstance(token, _Op):
            operands.append(token)
            continue
        if token == "q":
            saved_fonts.append(font)
        elif token == "Q":
            if saved_fonts:
                font = saved_fonts.pop()
        elif token == "BT":
            current, y = None, None
        elif token == "Tf" and len(operands) >= 2:
            font = fonts.get(operands[-2]) if isinstance(operands[-2], _Name) else None
        elif token in ("Td", "TD") and len(operands) >= 2:
            if _number(operands[-1]) != 0:
                current = None
        elif token == "Tm" and len(operands) >= 6:
            new_y = _number(operands[-1])
            if y is not None and new_y != y:
                current = None
            y = new_y
        elif token == "T*":
            current = None
        elif token == "Tj" and operands:
            show(operands[-1])
        elif token == "TJ" and operands:
            show(operands[-1])
        elif token in ("'", '"') and operands:
            current = None
            show(operands[-1])
        operands = []
    out: list[str | None] = []
    for pieces in lines:
        out.append(None if any(p is None for p in pieces) else "".join(pieces))
    return out


def _number(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


# --- lexer ----------------------------------------------------------------------------------------

class _Lexer:
    def __init__(self, data: bytes, position: int) -> None:
        self.data = data
        self.i = position

    def skip_space(self) -> int:
        data, n = self.data, len(self.data)
        while self.i < n:
            c = data[self.i]
            if c in _WHITESPACE:
                self.i += 1
            elif c == 0x25:  # % comment
                end = data.find(b"\n", self.i)
                self.i = n if end < 0 else end + 1
            else:
                break
        return self.i

    def tokens(self):
        while True:
            self.skip_space()
            if self.i >= len(self.data):
                return
            try:
                yield self.value(allow_ops=True)
            except ValueError:
                self.i += 1

    def value(self, allow_ops: bool = False) -> Any:
        token = self._token()
        if isinstance(token, _Op):
            if token == "<<":
                return self._dict()
            if token == "[":
                return self._array()
            if token in ("true", "false"):
                return token == "true"
            if token == "null":
                return None
            if not allow_ops and token in (">>", "]"):
                raise ValueError("unexpected close")
            if isinstance(token, _Op) and not allow_ops and token not in ("R",):
                raise ValueError(f"unexpected keyword {token!r}")
        if isinstance(token, int) and not allow_ops:
            save = self.i
            second = self._peek_token()
            if isinstance(second, int):
                third = self._peek_token()
                if third == _Op("R"):
                    return _Ref(token)
            self.i = save
        return token

    def _peek_token(self) -> Any:
        try:
            return self._token()
        except ValueError:
            return None

    def _dict(self) -> dict:
        out: dict[str, Any] = {}
        while True:
            self.skip_space()
            if self.data.startswith(b">>", self.i):
                self.i += 2
                return out
            key = self._token()
            if not isinstance(key, _Name):
                raise ValueError("dictionary key is not a name")
            out[str(key)] = self.value()

    def _array(self) -> list:
        out: list[Any] = []
        while True:
            self.skip_space()
            if self.i >= len(self.data):
                raise ValueError("unterminated array")
            if self.data[self.i] == 0x5D:
                self.i += 1
                return out
            out.append(self.value(allow_ops=False))

    def _token(self) -> Any:
        self.skip_space()
        data, n = self.data, len(self.data)
        if self.i >= n:
            raise ValueError("end of data")
        c = data[self.i:self.i + 1]
        if c == b"/":
            start = self.i + 1
            self.i = start
            while self.i < n and data[self.i] not in _WHITESPACE and data[self.i] not in _DELIMITERS:
                self.i += 1
            raw = data[start:self.i]
            name = re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]), raw)
            return _Name(name.decode("latin-1"))
        if c == b"(":
            return self._literal()
        if data.startswith(b"<<", self.i):
            self.i += 2
            return _Op("<<")
        if data.startswith(b">>", self.i):
            self.i += 2
            return _Op(">>")
        if c == b"<":
            end = data.find(b">", self.i)
            if end < 0:
                raise ValueError("unterminated hex string")
            digits = re.sub(rb"[^0-9A-Fa-f]", b"", data[self.i + 1:end])
            self.i = end + 1
            if len(digits) % 2:
                digits += b"0"
            return bytes.fromhex(digits.decode("ascii"))
        if c in (b"[", b"]", b"{", b"}"):
            self.i += 1
            return _Op(c.decode("ascii"))
        start = self.i
        while self.i < n and data[self.i] not in _WHITESPACE and data[self.i] not in _DELIMITERS:
            self.i += 1
        if self.i == start:
            self.i += 1
            raise ValueError("stray delimiter")
        word = data[start:self.i].decode("latin-1")
        try:
            return int(word)
        except ValueError:
            pass
        try:
            return float(word)
        except ValueError:
            return _Op(word)

    def _literal(self) -> bytes:
        data, n = self.data, len(self.data)
        self.i += 1
        depth, out = 1, bytearray()
        escapes = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12,
                   ord("("): 40, ord(")"): 41, ord("\\"): 92}
        while self.i < n:
            c = data[self.i]
            self.i += 1
            if c == 0x5C and self.i < n:
                e = data[self.i]
                self.i += 1
                if e in escapes:
                    out.append(escapes[e])
                elif 0x30 <= e <= 0x37:
                    digits = bytes([e])
                    while len(digits) < 3 and self.i < n and 0x30 <= data[self.i] <= 0x37:
                        digits += data[self.i:self.i + 1]
                        self.i += 1
                    out.append(int(digits, 8) & 0xFF)
                elif e == 0x0D:
                    if self.i < n and data[self.i] == 0x0A:
                        self.i += 1
                elif e != 0x0A:
                    out.append(e)
            elif c == 0x28:
                depth += 1
                out.append(c)
            elif c == 0x29:
                depth -= 1
                if depth == 0:
                    return bytes(out)
                out.append(c)
            else:
                out.append(c)
        raise ValueError("unterminated literal string")


def _corpus_relative(source: Path, corpus_root: str | Path | None) -> str | None:
    if corpus_root is None:
        return None
    try:
        return source.resolve().relative_to(Path(corpus_root).resolve()).as_posix()
    except ValueError:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", help="pdf to read")
    parser.add_argument("--corpus-root", default=None,
                        help="corpus root, so the result carries a corpus-relative path")
    arguments = parser.parse_args(argv)
    result = capture_pdf(arguments.path, corpus_root=arguments.corpus_root)
    json.dump(result, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
