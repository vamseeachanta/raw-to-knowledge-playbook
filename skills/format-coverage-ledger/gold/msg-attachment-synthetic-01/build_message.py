"""Write the synthetic gold-case message msg-attachment-synthetic-01 (issue #33).

The message is written stream by stream as a Compound File Binary container
(MS-CFB version 3) holding Outlook Item storages (MS-OXMSG), so the same bytes
come out on every run and no corpus file is needed. It holds only the storages
and streams the msg attachment-harvest lane reads (message and attachment
property streams, name and MIME strings, payload streams and one embedded
message); it carries no body, recipients or transport headers, so it is not
claimed to open in a mail client. The values a reader takes from it are listed
by hand in ``expected.json``.

Attachments, in storage order:

1. ``rates.xlsx``, by value, 4400 bytes (regular FAT sectors).
2. ``image001.png``, by value, inline (it carries a content id), 22 bytes.
3. ``Forwarded``, an embedded message holding one attachment:
   3.1 ``notes.pdf``, by value, 66 bytes.
4. ``linked.docx``, by reference: the message holds its name, not its data.
5. ``scan``, by value, 46 bytes, with no file extension and the MIME type
   ``application/pdf``, which is how a scanner's mail often arrives.

The payloads are short ASCII texts, not real workbooks, images or PDFs; the
lane inventories attachments and does not open them.

Usage: ``python3 build_message.py <out.msg>``. Python 3 standard library only.
"""
from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

SECTOR = 512
MINI = 64
CUTOFF = 4096
FREE = 0xFFFFFFFF
END = 0xFFFFFFFE
FATSECT = 0xFFFFFFFD
NOSTREAM = 0xFFFFFFFF


# --- a minimal MS-CFB v3 writer (same method as tests/test_msg_attachment_harvest.py) ---

def _flatten(tree: dict) -> list[dict]:
    """Directory entries in id order; entry 0 is the root storage."""
    entries: list[dict] = [{"name": "Root Entry", "type": 5, "children": [], "data": b""}]

    def add(parent: int, node: dict) -> None:
        for name, value in node.items():
            index = len(entries)
            if isinstance(value, dict):
                entries.append({"name": name, "type": 1, "children": [], "data": b""})
                entries[parent]["children"].append(index)
                add(index, value)
            else:
                entries.append({"name": name, "type": 2, "children": [], "data": bytes(value)})
                entries[parent]["children"].append(index)

    add(0, tree)
    return entries


def build_cfb(tree: dict) -> bytes:
    entries = _flatten(tree)
    ministream = bytearray()
    minifat: list[int] = []
    for entry in entries:
        data = entry["data"]
        if entry["type"] == 2 and 0 < len(data) < CUTOFF:
            start = len(ministream) // MINI
            count = math.ceil(len(data) / MINI)
            entry["start"] = start
            minifat.extend(list(range(start + 1, start + count)) + [END])
            ministream.extend(data + b"\0" * (count * MINI - len(data)))
        elif entry["type"] == 2 and len(data) == 0:
            entry["start"] = END

    big = [entry for entry in entries if entry["type"] == 2 and len(entry["data"]) >= CUTOFF]
    dir_count = math.ceil(len(entries) * 128 / SECTOR)
    minifat_count = math.ceil(len(minifat) * 4 / SECTOR)
    ministream_count = math.ceil(len(ministream) / SECTOR)
    big_counts = [math.ceil(len(entry["data"]) / SECTOR) for entry in big]
    body = dir_count + minifat_count + ministream_count + sum(big_counts)
    fat_count = 1
    while math.ceil((body + fat_count) * 4 / SECTOR) > fat_count:
        fat_count += 1

    fat = [FATSECT] * fat_count
    sectors: list[bytes] = []

    def chain(payload: bytes, count: int) -> int:
        start = fat_count + len(sectors)
        for offset in range(count):
            fat.append(start + offset + 1 if offset < count - 1 else END)
            sectors.append(payload[offset * SECTOR:(offset + 1) * SECTOR].ljust(SECTOR, b"\0"))
        return start

    # Directory sectors are written last but their place is reserved first.
    dir_start = fat_count
    fat.extend(list(range(dir_start + 1, dir_start + dir_count)) + [END])
    sectors.extend([b""] * dir_count)
    minifat_start = chain(b"".join(struct.pack("<I", value) for value in minifat), minifat_count) \
        if minifat_count else END
    root_start = chain(bytes(ministream), ministream_count) if ministream_count else END
    for entry, count in zip(big, big_counts):
        entry["start"] = chain(entry["data"], count)
    entries[0]["start"] = root_start
    entries[0]["size"] = len(ministream)

    for entry in entries:
        children = entry["children"]
        entry["child"] = children[0] if children else NOSTREAM
        for position, child in enumerate(children):
            entries[child]["right"] = children[position + 1] if position + 1 < len(children) else NOSTREAM
    directory = bytearray()
    for entry in entries:
        name = entry["name"].encode("utf-16-le") + b"\0\0"
        size = entry.get("size", len(entry["data"]))
        start = entry.get("start", 0)
        directory += (
            name.ljust(64, b"\0")
            + struct.pack("<HBB", len(name), entry["type"], 1)
            + struct.pack("<III", NOSTREAM, entry.get("right", NOSTREAM), entry["child"])
            + b"\0" * 16 + b"\0" * 4 + b"\0" * 16
            + struct.pack("<IQ", start, size)
        )
    unused = b"\0" * 64 + struct.pack("<HBB", 0, 0, 0) + struct.pack("<III", NOSTREAM, NOSTREAM, NOSTREAM) \
        + b"\0" * 40 + struct.pack("<IQ", 0, 0)
    while len(directory) < dir_count * SECTOR:
        directory += unused
    for offset in range(dir_count):
        sectors[offset] = bytes(directory[offset * SECTOR:(offset + 1) * SECTOR])

    fat.extend([FREE] * (fat_count * SECTOR // 4 - len(fat)))
    fat_bytes = b"".join(struct.pack("<I", value) for value in fat)
    difat = list(range(fat_count)) + [FREE] * (109 - fat_count)
    header = (
        bytes.fromhex("D0CF11E0A1B11AE1") + b"\0" * 16
        + struct.pack("<HHHHH", 0x003E, 3, 0xFFFE, 9, 6) + b"\0" * 6
        + struct.pack("<IIIIIIIII", 0, fat_count, dir_start, 0, CUTOFF,
                      minifat_start, minifat_count, END, 0)
        + b"".join(struct.pack("<I", value) for value in difat)
    )
    assert len(header) == SECTOR
    return header + fat_bytes + b"".join(sectors)


# --- MS-OXMSG helpers -------------------------------------------------------------

def unicode_prop(prop_id: int, text: str) -> tuple[str, bytes]:
    return f"__substg1.0_{prop_id:04X}001F", text.encode("utf-16-le")


def properties(header: int, values: dict[int, int]) -> bytes:
    """A __properties_version1.0 stream with PtypInteger32 entries."""
    body = b"\0" * header
    for prop_id, value in values.items():
        body += struct.pack("<HHI", 0x0003, prop_id, 0x0002) + struct.pack("<I", value) + b"\0" * 4
    return body


def attachment(method: int, *, data: bytes | None = None, long_name: str | None = None,
               short_name: str | None = None, display: str | None = None,
               mime: str | None = None, content_id: str | None = None,
               embedded: dict | None = None) -> dict:
    node: dict = {"__properties_version1.0": properties(8, {0x3705: method})}
    for prop_id, text in ((0x3707, long_name), (0x3704, short_name), (0x3001, display),
                          (0x370E, mime), (0x3712, content_id)):
        if text is not None:
            key, value = unicode_prop(prop_id, text)
            node[key] = value
    if data is not None:
        node["__substg1.0_37010102"] = data
    if embedded is not None:
        node["__substg1.0_3701000D"] = embedded
    return node


def message(attachments: list[dict], *, header: int = 32, subject: str = "Synthetic thread") -> dict:
    key, value = unicode_prop(0x0037, subject)
    node: dict = {"__properties_version1.0": properties(header, {}), key: value}
    if header == 32:  # a top-level message carries the named-property mapping storage
        node["__nameid_version1.0"] = {f"__substg1.0_000{n}0102": b"" for n in (2, 3, 4)}
    for index, item in enumerate(attachments):
        node[f"__attach_version1.0_#{index:08X}"] = item
    return node


WORKBOOK_BYTES = b"synthetic workbook payload, not a real xlsx\n" * 100
IMAGE_BYTES = b"synthetic png payload\n"
NOTES_BYTES = b"synthetic pdf payload\n" * 3
SCAN_BYTES = b"synthetic scan payload\n" * 2


def message_tree() -> dict:
    nested = message([attachment(1, data=NOTES_BYTES, long_name="notes.pdf")], header=24,
                     subject="Forwarded")
    return message([
        attachment(1, data=WORKBOOK_BYTES, long_name="rates.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        attachment(1, data=IMAGE_BYTES, long_name="image001.png", mime="image/png",
                   content_id="image001.png@01D00000"),
        attachment(5, display="Forwarded", embedded=nested),
        attachment(2, long_name="linked.docx"),
        attachment(1, data=SCAN_BYTES, long_name="scan", mime="application/pdf"),
    ], subject="Synthetic gold case")


def build_message(out: str | Path) -> Path:
    """Write the gold-case message to ``out`` and return its path."""
    path = Path(out)
    path.write_bytes(build_cfb(message_tree()))
    return path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: build_message.py <out.msg>")
    build_message(sys.argv[1])
