"""Harvest the attachments of an Outlook .msg file straight from its compound-file streams.

Why this lane exists
--------------------
The text lane reads a .msg file as its message thread text, so a mail that
carries the calculation workbook, the drawing or the report as an attachment
arrives faithful but incomplete: the attachments are dropped. This resource is
the inventory-then-recurse step for that container format (issue #33, the
confidence programme): every attachment is recorded with its name, size and
sha256 in the parent's capture, format-lane attachments are routed to the lane
that reads them, images are inventory-only, and an embedded message is opened
by this same lane so its own attachments are counted too.

Method
------
A .msg file is a Compound File Binary container (MS-CFB) whose storages and
streams follow the Outlook Item format (MS-OXMSG). Nothing here is inferred:
every reported value is read from a stream.

- Container: the 512-byte header gives the sector size (version 3: 512 bytes,
  version 4: 4096 bytes), the FAT sector list (header DIFAT, then any DIFAT
  sectors), the directory start, the mini-stream cutoff and the mini FAT. A
  stream shorter than the cutoff lives in the mini stream held by the root
  entry; a longer one is a FAT sector chain. Every chain is bounded: a loop, an
  out-of-range sector or a chain shorter than the stream size is refused.
- Attachments: each ``__attach_version1.0_#XXXXXXXX`` storage of the message.
- Name: ``PidTagAttachLongFilename`` (0x3707), else ``PidTagAttachFilename``
  (0x3704), else ``PidTagDisplayName`` (0x3001), from ``__substg1.0_PPPPTTTT``
  string streams (``001F`` UTF-16LE, ``001E`` 8-bit).
- Method: ``PidTagAttachMethod`` (0x3705), a PtypInteger32 entry of the
  attachment's ``__properties_version1.0`` stream (8-byte header, 16-byte
  entries).
- Payload: ``PidTagAttachDataBinary`` (``__substg1.0_37010102``) for an
  attachment stored by value; its size and sha256 are reported. An embedded
  message (method 5) is the ``__substg1.0_3701000D`` storage and is read by
  this lane in turn. Other methods (by reference, OLE storage, web reference)
  report ``sha256: null`` with a note, never a guessed value.
- Routing: ``next_lane`` comes from the attachment's file extension (an
  embedded message is ``msg``); when the name has no known extension it comes
  from the attachment's MIME type (``PidTagAttachMimeTag``, 0x370E; parameters
  and case ignored, ``image/*`` is an image). A known extension wins over a
  different MIME type. ``route_basis`` states which one routed the attachment.
  A format lane is ``action: recurse``, an image is ``action: inventory-only``,
  anything else (``application/octet-stream`` included) is ``not established``
  with ``route_basis: null``.
  ``PidTagAttachContentId`` (0x3712) marks an inline image.
- ``derived_name`` follows the ledger convention ``<parent>__att-<NN>-<name>``;
  nested attachments chain the prefix. The name is reduced to its last path
  part and to safe characters, so ``--extract-dir`` can never write outside
  the directory it is given.

Provenance: the result carries the file sha256 and, when a corpus root is given,
the corpus-relative path. No absolute host path is ever emitted. Payload bytes
are written only when an extract directory is named, which keeps raw binaries
out of a committed page.

Still not captured by this lane (declared in every result, never silently
dropped): the message body (the text lane holds it), the RTF and HTML bodies,
recipients and headers, by-reference attachment data, OLE storage attachment
contents, and the contents of signed or encrypted (S/MIME) parts.

Usage
-----
``python3 msg_attachment_harvest.py <message.msg> [--corpus-root $CORPUS_ROOT]
[--extract-dir DIR]`` prints the capture as JSON on stdout. Python 3 standard
library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any

__all__ = ["harvest_msg", "CAPTURED", "KNOWN_LOSS", "LANE"]

LANE = "msg-attachment-harvest"

CAPTURED = (
    "attachment names",
    "attachment methods",
    "by-value attachment size and sha256",
    "attachment MIME type and inline marker",
    "embedded message attachments, recursively",
    "routing of each attachment to its format lane",
)

KNOWN_LOSS = (
    "message body",
    "RTF and HTML bodies",
    "recipients and transport headers",
    "by-reference attachment data",
    "OLE storage attachment contents",
    "signed or encrypted (S/MIME) part contents",
)

SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
ENDOFCHAIN = 0xFFFFFFFE
FREESECT = 0xFFFFFFFF
NOSTREAM = 0xFFFFFFFF
MAX_SECTOR = 0xFFFFFFFA
READ_LIMIT_BYTES = 256 << 20  # whole file; a larger file is refused, not read
MAX_DEPTH = 8  # embedded messages within embedded messages

PROPERTIES = "__properties_version1.0"
ATTACH_STORAGE = re.compile(r"__attach_version1\.0_#[0-9A-Fa-f]{8}$")
PROP_LONG_NAME = 0x3707
PROP_SHORT_NAME = 0x3704
PROP_DISPLAY_NAME = 0x3001
PROP_MIME = 0x370E
PROP_CONTENT_ID = 0x3712
PROP_METHOD = 0x3705
DATA_STREAM = "__substg1.0_37010102"
EMBEDDED_STORAGE = "__substg1.0_3701000D"

METHODS = {
    0: "none",
    1: "by-value",
    2: "by-reference",
    3: "by-reference-resolve",
    4: "by-reference-only",
    5: "embedded-message",
    6: "ole-storage",
    7: "by-web-reference",
}

FORMAT_LANES = {
    ".xlsx": "xlsx", ".xlsm": "xlsx", ".xls": "xls",
    ".docx": "docx", ".doc": "doc",
    ".pptx": "pptx", ".ppt": "ppt",
    ".pdf": "pdf", ".msg": "msg",
    ".csv": "csv", ".txt": "txt",
    ".zip": "zip", ".kmz": "zip", ".kml": "kml",
}
# IANA media types of the format lanes, used only when the name has no known extension.
FORMAT_MIME_TYPES = {
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.ms-excel.sheet.macroenabled.12": "xlsx",
    "application/vnd.ms-excel": "xls",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/msword": "doc",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.ms-powerpoint": "ppt",
    "application/pdf": "pdf", "application/vnd.ms-outlook": "msg",
    "text/csv": "csv", "text/plain": "txt",
    "application/zip": "zip", "application/vnd.google-earth.kmz": "zip",
    "application/vnd.google-earth.kml+xml": "kml",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".emf", ".wmf"}
SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def harvest_msg(path: str | Path, corpus_root: str | Path | None = None,
                extract_dir: str | Path | None = None) -> dict[str, Any]:
    """Inventory every attachment of a .msg file, recursing into embedded messages.

    Raises ValueError when the file is not a Compound File, is truncated or
    corrupt, or holds no Outlook message properties. Never raises on a message
    that simply has no attachments.
    """
    source = Path(path)
    if source.stat().st_size > READ_LIMIT_BYTES:
        raise ValueError(f"{source.name} is over the {READ_LIMIT_BYTES} byte read limit")
    blob = source.read_bytes()
    container = _CompoundFile(blob, source.name)
    root = container.root
    if PROPERTIES not in container.children(root):
        raise ValueError(f"{source.name} holds no {PROPERTIES} stream; it is not an Outlook message")
    out = Path(extract_dir) if extract_dir is not None else None
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
    attachments = _attachments(container, root, source.stem, out, depth=0)
    return {
        "source": {
            "name": source.name,
            "sha256": hashlib.sha256(blob).hexdigest(),
            "corpus_relative_path": _corpus_relative(source, corpus_root),
        },
        "lane": LANE,
        "attachments": attachments,
        "attachment_count": len(attachments),
        "attachment_count_including_nested": _count(attachments),
        "completeness": "partial",
        "captured": list(CAPTURED),
        "known_loss": list(KNOWN_LOSS),
    }


def _attachments(container: _CompoundFile, storage: int, prefix: str,
                 out: Path | None, depth: int) -> list[dict[str, Any]]:
    children = container.children(storage)
    names = sorted(name for name in children if ATTACH_STORAGE.match(name))
    return [
        _attachment(container, children[name], f"{prefix}__att-{position:02d}", out, depth)
        for position, name in enumerate(names, start=1)
    ]


def _attachment(container: _CompoundFile, storage: int, prefix: str,
                out: Path | None, depth: int) -> dict[str, Any]:
    children = container.children(storage)
    name = (_string(container, children, PROP_LONG_NAME)
            or _string(container, children, PROP_SHORT_NAME)
            or _string(container, children, PROP_DISPLAY_NAME))
    method_code = _integer32(container, children, PROP_METHOD)
    method = METHODS.get(method_code, "not established") if method_code is not None else "not established"
    record: dict[str, Any] = {
        "name": name,
        "method": method,
        "mime_type": _string(container, children, PROP_MIME),
        "inline": _string(container, children, PROP_CONTENT_ID) is not None,
        "size": None,
        "sha256": None,
        "derived_name": None,
        "extracted": False,
    }
    if EMBEDDED_STORAGE in children:
        record.update(next_lane="msg", action="recurse", route_basis="embedded message")
        record["derived_name"] = f"{prefix}-{_safe(name or 'message')}.msg"
        if depth + 1 > MAX_DEPTH:
            record["note"] = f"not established: embedded deeper than {MAX_DEPTH} levels"
            record["attachments"] = []
        else:
            record["attachments"] = _attachments(container, children[EMBEDDED_STORAGE], prefix, out, depth + 1)
        return record
    lane, action, basis = _route(name, record.get("mime_type"))
    record.update(next_lane=lane, action=action, route_basis=basis)
    record["derived_name"] = f"{prefix}-{_safe(name or 'attachment')}"
    if DATA_STREAM not in children:
        record["note"] = "not established: data is not stored in the message"
        return record
    data = container.stream(children[DATA_STREAM])
    record["size"] = len(data)
    record["sha256"] = hashlib.sha256(data).hexdigest()
    if out is not None:
        (out / record["derived_name"]).write_bytes(data)
        record["extracted"] = True
    return record


def _route(name: str | None, mime_type: str | None = None) -> tuple[str, str, str | None]:
    extension = Path(name).suffix.lower() if name else ""
    if extension in IMAGE_EXTENSIONS:
        return "image", "inventory-only", "extension"
    if extension in FORMAT_LANES:
        return FORMAT_LANES[extension], "recurse", "extension"
    media = (mime_type or "").split(";", 1)[0].strip().lower()
    if media.startswith("image/") and len(media) > len("image/"):
        return "image", "inventory-only", "mime type"
    if media in FORMAT_MIME_TYPES:
        return FORMAT_MIME_TYPES[media], "recurse", "mime type"
    return "not established", "not established", None


def _safe(name: str) -> str:
    last = re.split(r"[\\/]", name)[-1]
    cleaned = SAFE_NAME.sub("_", last).lstrip(".")
    return cleaned or "attachment"


def _string(container: _CompoundFile, children: dict[str, int], prop_id: int) -> str | None:
    for suffix, encoding in (("001F", "utf-16-le"), ("001E", "cp1252")):
        key = f"__substg1.0_{prop_id:04X}{suffix}"
        if key in children:
            text = container.stream(children[key]).decode(encoding, errors="replace").rstrip("\0")
            return text or None
    return None


def _integer32(container: _CompoundFile, children: dict[str, int], prop_id: int) -> int | None:
    if PROPERTIES not in children:
        return None
    data = container.stream(children[PROPERTIES])
    for offset in range(8, len(data) - 15, 16):  # attachment objects: 8-byte header
        prop_type, entry_id = struct.unpack_from("<HH", data, offset)
        if entry_id == prop_id and prop_type == 0x0003:
            return struct.unpack_from("<i", data, offset + 8)[0]
    return None


def _count(attachments: list[dict[str, Any]]) -> int:
    return sum(1 + _count(item.get("attachments", [])) for item in attachments)


class _CompoundFile:
    """Read-only MS-CFB reader: directory tree, FAT and mini-FAT stream chains."""

    def __init__(self, blob: bytes, label: str) -> None:
        self.blob = blob
        self.label = label
        if len(blob) < 512 or blob[:8] != SIGNATURE:
            raise ValueError(f"{label} is not a Compound File (MS-CFB signature missing)")
        (major, byte_order, sector_shift, mini_shift) = struct.unpack_from("<HHHH", blob, 0x1A)
        if byte_order != 0xFFFE or (major, sector_shift) not in ((3, 9), (4, 12)) or mini_shift != 6:
            raise ValueError(f"{label} has an unsupported Compound File header")
        self.sector_size = 1 << sector_shift
        self.mini_size = 1 << mini_shift
        (fat_count, dir_start, _, self.cutoff, minifat_start, minifat_count,
         difat_start, difat_count) = struct.unpack_from("<IIIIIIII", blob, 0x2C)
        self.sector_count = (len(blob) - self.sector_size) // self.sector_size if len(blob) > self.sector_size else 0
        fat_sectors = [value for value in struct.unpack_from("<109I", blob, 0x4C) if value <= MAX_SECTOR]
        per_difat = self.sector_size // 4 - 1
        sector, seen = difat_start, set()
        while sector <= MAX_SECTOR and len(seen) < difat_count:
            if sector in seen:
                raise ValueError(f"{label} has a looping DIFAT chain")
            seen.add(sector)
            values = struct.unpack_from(f"<{per_difat + 1}I", self._sector(sector))
            fat_sectors.extend(value for value in values[:per_difat] if value <= MAX_SECTOR)
            sector = values[per_difat]
        fat_sectors = fat_sectors[:fat_count]
        if len(fat_sectors) != fat_count:
            raise ValueError(f"{label} lists {fat_count} FAT sectors but locates {len(fat_sectors)}")
        self.fat = [value for sector in fat_sectors
                    for value in struct.unpack(f"<{self.sector_size // 4}I", self._sector(sector))]
        directory = self._chain_bytes(dir_start)
        self.entries = [self._entry(directory, offset) for offset in range(0, len(directory) - 127, 128)]
        if not self.entries or self.entries[0]["type"] != 5:
            raise ValueError(f"{label} has no root directory entry")
        self.root = 0
        root = self.entries[0]
        self.ministream = self._chain_bytes(root["start"])[:root["size"]] if root["size"] else b""
        minifat_bytes = self._chain_bytes(minifat_start) if minifat_count else b""
        self.minifat = list(struct.unpack(f"<{len(minifat_bytes) // 4}I", minifat_bytes))
        self._children: dict[int, dict[str, int]] = {}

    def _sector(self, sector: int) -> bytes:
        start = (sector + 1) * self.sector_size
        if sector > MAX_SECTOR or start + self.sector_size > len(self.blob):
            raise ValueError(f"{self.label} is truncated or corrupt: sector {sector} is outside the file")
        return self.blob[start:start + self.sector_size]

    def _chain(self, start: int, table: list[int]) -> list[int]:
        chain, sector = [], start
        while sector != ENDOFCHAIN:
            if sector >= len(table) or len(chain) > len(table):
                raise ValueError(f"{self.label} is truncated or corrupt: a sector chain leaves its table")
            chain.append(sector)
            sector = table[sector]
        return chain

    def _chain_bytes(self, start: int) -> bytes:
        return b"".join(self._sector(sector) for sector in self._chain(start, self.fat))

    def _entry(self, directory: bytes, offset: int) -> dict[str, Any]:
        name_length, entry_type = struct.unpack_from("<HB", directory, offset + 64)
        left, right, child = struct.unpack_from("<III", directory, offset + 68)
        start, size = struct.unpack_from("<IQ", directory, offset + 116)
        if self.sector_size == 512:
            size &= 0xFFFFFFFF  # version 3: the high half is undefined
        name = directory[offset:offset + max(0, min(name_length, 64) - 2)].decode("utf-16-le", errors="replace")
        return {"name": name, "type": entry_type, "left": left, "right": right,
                "child": child, "start": start, "size": size}

    def children(self, storage: int) -> dict[str, int]:
        """Names of a storage's direct children mapped to their entry ids."""
        if storage not in self._children:
            found: dict[str, int] = {}
            pending, seen = [self.entries[storage]["child"]], set()
            while pending:
                index = pending.pop()
                if index == NOSTREAM:
                    continue
                if index in seen or index >= len(self.entries):
                    raise ValueError(f"{self.label} has a corrupt directory tree")
                seen.add(index)
                entry = self.entries[index]
                found[entry["name"]] = index
                pending.extend((entry["left"], entry["right"]))
            self._children[storage] = found
        return self._children[storage]

    def stream(self, index: int) -> bytes:
        entry = self.entries[index]
        size = entry["size"]
        if entry["type"] != 2:
            raise ValueError(f"{self.label}: entry {entry['name']} is not a stream")
        if size == 0:
            return b""
        if size < self.cutoff:
            chain = self._chain(entry["start"], self.minifat)
            data = b"".join(self.ministream[sector * self.mini_size:(sector + 1) * self.mini_size]
                            for sector in chain)
        else:
            data = self._chain_bytes(entry["start"])
        if len(data) < size:
            raise ValueError(f"{self.label} is truncated or corrupt: stream {entry['name']} is short")
        return data[:size]


def _corpus_relative(source: Path, corpus_root: str | Path | None) -> str | None:
    if corpus_root is None:
        return None
    try:
        return str(source.resolve().relative_to(Path(corpus_root).resolve()))
    except ValueError:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", help="message to read")
    parser.add_argument("--corpus-root", default=None,
                        help="corpus root, so the result carries a corpus-relative path")
    parser.add_argument("--extract-dir", default=None,
                        help="write by-value attachment bytes here under their derived names")
    arguments = parser.parse_args(argv)
    result = harvest_msg(arguments.path, corpus_root=arguments.corpus_root,
                         extract_dir=arguments.extract_dir)
    json.dump(result, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
