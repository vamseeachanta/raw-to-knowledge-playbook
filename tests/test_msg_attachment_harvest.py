"""Tests for the dependency-free msg attachment harvest lane (issue #33).

Fixtures are synthetic Outlook messages written here as Compound File Binary
(MS-CFB version 3) containers holding MS-OXMSG storages and streams, so the test
needs no third-party reader and no corpus file. The expected names, sizes and
digests are those of the bytes written below.
"""
from __future__ import annotations

import hashlib
import json
import math
import struct
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO_ROOT = Path(__file__).resolve().parents[1]
RESOURCE = REPO_ROOT / "skills" / "format-coverage-ledger" / "resources" / "msg_attachment_harvest.py"
sys.path.insert(0, str(RESOURCE.parent))

from msg_attachment_harvest import harvest_msg  # noqa: E402

SECTOR = 512
MINI = 64
CUTOFF = 4096
FREE = 0xFFFFFFFF
END = 0xFFFFFFFE
FATSECT = 0xFFFFFFFD
NOSTREAM = 0xFFFFFFFF


# --- a minimal MS-CFB v3 writer --------------------------------------------------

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


WORKBOOK_BYTES = bytes(range(256)) * 20          # 5120 bytes: regular sectors
IMAGE_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x01" * 120  # ministream
NOTES_BYTES = b"%PDF-1.4 synthetic\n" * 10


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def thread_tree() -> dict:
    nested = message([attachment(1, data=NOTES_BYTES, long_name="notes.pdf")], header=24,
                     subject="Forwarded")
    return message([
        attachment(1, data=WORKBOOK_BYTES, long_name="rates.xlsx", short_name="RATES~1.XLS",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        attachment(1, data=IMAGE_BYTES, long_name="image001.png", mime="image/png",
                   content_id="image001.png@01D00000"),
        attachment(5, display="Forwarded", embedded=nested),
        attachment(2, long_name="linked.docx"),
        attachment(1, data=b"plain", short_name="README.TXT"),
    ])


class MsgAttachmentHarvestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / "thread.msg"
        self.path.write_bytes(build_cfb(thread_tree()))
        self.result = harvest_msg(self.path)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_every_top_level_attachment_is_recorded(self) -> None:
        names = [item["name"] for item in self.result["attachments"]]
        self.assertEqual(names, ["rates.xlsx", "image001.png", "Forwarded", "linked.docx", "README.TXT"])
        self.assertEqual(self.result["attachment_count"], 5)
        self.assertEqual(self.result["attachment_count_including_nested"], 6)

    def test_by_value_payload_has_size_and_sha256(self) -> None:
        workbook, image = self.result["attachments"][:2]
        self.assertEqual(workbook["size"], len(WORKBOOK_BYTES))
        self.assertEqual(workbook["sha256"], sha(WORKBOOK_BYTES))
        self.assertEqual(image["size"], len(IMAGE_BYTES))
        self.assertEqual(image["sha256"], sha(IMAGE_BYTES))
        self.assertEqual(workbook["method"], "by-value")
        self.assertEqual(workbook["mime_type"],
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def test_format_lane_and_image_routing(self) -> None:
        workbook, image, _, _, readme = self.result["attachments"]
        self.assertEqual(workbook["next_lane"], "xlsx")
        self.assertEqual(workbook["action"], "recurse")
        self.assertEqual(workbook["derived_name"], "thread__att-01-rates.xlsx")
        self.assertEqual(image["next_lane"], "image")
        self.assertEqual(image["action"], "inventory-only")
        self.assertTrue(image["inline"])
        self.assertEqual(readme["next_lane"], "txt")

    def test_embedded_message_is_recursed_in_this_lane(self) -> None:
        embedded = self.result["attachments"][2]
        self.assertEqual(embedded["method"], "embedded-message")
        self.assertEqual(embedded["next_lane"], "msg")
        self.assertEqual(embedded["route_basis"], "embedded message")
        self.assertIsNone(embedded["sha256"])
        nested = embedded["attachments"]
        self.assertEqual(len(nested), 1)
        self.assertEqual(nested[0]["name"], "notes.pdf")
        self.assertEqual(nested[0]["sha256"], sha(NOTES_BYTES))
        self.assertEqual(nested[0]["derived_name"], "thread__att-03__att-01-notes.pdf")

    def test_reference_attachment_data_is_not_established(self) -> None:
        linked = self.result["attachments"][3]
        self.assertEqual(linked["method"], "by-reference")
        self.assertIsNone(linked["sha256"])
        self.assertIsNone(linked["size"])
        self.assertEqual(linked["note"], "not established: data is not stored in the message")

    def test_extension_routes_and_states_its_basis(self) -> None:
        workbook = self.result["attachments"][0]
        self.assertEqual(workbook["route_basis"], "extension")
        self.assertEqual(self.result["attachments"][3]["route_basis"], "extension")

    def test_short_name_used_when_no_long_name(self) -> None:
        self.assertEqual(self.result["attachments"][4]["name"], "README.TXT")

    def test_provenance_and_declared_loss(self) -> None:
        source = self.result["source"]
        self.assertEqual(source["name"], "thread.msg")
        self.assertEqual(source["sha256"], sha(self.path.read_bytes()))
        self.assertIsNone(source["corpus_relative_path"])
        self.assertEqual(self.result["completeness"], "partial")
        self.assertIn("message body", self.result["known_loss"])
        self.assertIn("by-reference attachment data", self.result["known_loss"])
        relative = harvest_msg(self.path, corpus_root=self.root)["source"]["corpus_relative_path"]
        self.assertEqual(relative, "thread.msg")

    def test_extract_dir_writes_payloads_under_derived_names(self) -> None:
        out = self.root / "out"
        result = harvest_msg(self.path, extract_dir=out)
        written = sorted(path.name for path in out.iterdir())
        self.assertEqual(written, ["thread__att-01-rates.xlsx", "thread__att-02-image001.png",
                                   "thread__att-03__att-01-notes.pdf", "thread__att-05-README.TXT"])
        self.assertEqual(sha((out / "thread__att-01-rates.xlsx").read_bytes()), sha(WORKBOOK_BYTES))
        self.assertTrue(result["attachments"][0]["extracted"])
        self.assertFalse(result["attachments"][3]["extracted"])

    def test_hostile_attachment_name_cannot_leave_the_extract_dir(self) -> None:
        path = self.root / "hostile.msg"
        path.write_bytes(build_cfb(message([attachment(1, data=b"x", long_name="..\\..\\evil.xlsx")])))
        out = self.root / "out"
        result = harvest_msg(path, extract_dir=out)
        derived = result["attachments"][0]["derived_name"]
        self.assertNotIn("/", derived)
        self.assertNotIn("\\", derived)
        self.assertFalse(derived.startswith("."))
        self.assertEqual([item.parent for item in out.iterdir()], [out])

    def test_not_a_compound_file_is_refused(self) -> None:
        path = self.root / "plain.msg"
        path.write_bytes(b"From: nobody\n\nnot an Outlook file")
        with self.assertRaisesRegex(ValueError, "not a Compound File"):
            harvest_msg(path)

    def test_compound_file_without_message_properties_is_refused(self) -> None:
        path = self.root / "other.msg"
        path.write_bytes(build_cfb({"WordDocument": b"\0" * 100}))
        with self.assertRaisesRegex(ValueError, "not an Outlook message"):
            harvest_msg(path)

    def test_truncated_file_is_refused(self) -> None:
        path = self.root / "short.msg"
        path.write_bytes(self.path.read_bytes()[:1500])
        with self.assertRaises(ValueError):
            harvest_msg(path)

    def test_message_without_attachments(self) -> None:
        path = self.root / "empty.msg"
        path.write_bytes(build_cfb(message([])))
        result = harvest_msg(path)
        self.assertEqual(result["attachments"], [])
        self.assertEqual(result["attachment_count"], 0)

    def test_cli_json_has_no_absolute_path(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(RESOURCE), str(self.path), "--corpus-root", str(self.root)],
            capture_output=True, text=True, check=True,
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["attachment_count"], 5)
        self.assertNotIn(str(self.root), completed.stdout)


if __name__ == "__main__":
    unittest.main()


class MimeRoutingTest(unittest.TestCase):
    """An attachment with no known extension is routed by its MIME type (0x370E)."""

    def harvest(self, *items: dict) -> list[dict]:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "mime.msg"
            path.write_bytes(build_cfb(message(list(items))))
            return harvest_msg(path)["attachments"]

    def test_extensionless_pdf_goes_to_the_pdf_lane(self) -> None:
        (scan,) = self.harvest(attachment(1, data=NOTES_BYTES, long_name="scan",
                                          mime="application/pdf"))
        self.assertEqual(scan["next_lane"], "pdf")
        self.assertEqual(scan["action"], "recurse")
        self.assertEqual(scan["route_basis"], "mime type")

    def test_mime_parameters_and_case_are_ignored(self) -> None:
        (sheet, image) = self.harvest(
            attachment(1, data=b"x", long_name="export",
                       mime="Application/VND.openxmlformats-officedocument.spreadsheetml.sheet; name=export"),
            attachment(1, data=b"y", long_name="photo", mime="image/heic"))
        self.assertEqual(sheet["next_lane"], "xlsx")
        self.assertEqual(image["next_lane"], "image")
        self.assertEqual(image["action"], "inventory-only")
        self.assertEqual(image["route_basis"], "mime type")

    def test_known_extension_wins_over_a_different_mime_type(self) -> None:
        (item,) = self.harvest(attachment(1, data=b"z", long_name="rates.xlsx",
                                          mime="application/octet-stream"))
        self.assertEqual(item["next_lane"], "xlsx")
        self.assertEqual(item["route_basis"], "extension")

    def test_unknown_or_generic_mime_type_stays_not_established(self) -> None:
        (blob, bare) = self.harvest(
            attachment(1, data=b"a", long_name="blob", mime="application/octet-stream"),
            attachment(1, data=b"b", long_name="bare"))
        for item in (blob, bare):
            self.assertEqual(item["next_lane"], "not established")
            self.assertEqual(item["action"], "not established")
            self.assertIsNone(item["route_basis"])
