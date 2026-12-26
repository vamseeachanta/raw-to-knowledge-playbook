"""Tests for the dependency-free pdf text-layer lane (issue #33).

Fixtures are synthetic pdfs written here object by object, so the test needs
no third-party reader and no corpus file. The expected lines are the literal
strings shown in those content streams.
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory

REPO_ROOT = Path(__file__).resolve().parents[1]
RESOURCE = REPO_ROOT / "skills" / "format-coverage-ledger" / "resources" / "pdf_text_capture.py"
sys.path.insert(0, str(RESOURCE.parent))

from pdf_text_capture import KNOWN_LOSS, LANE, capture_pdf  # noqa: E402

FONT = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"


def write_pdf(path: Path, content: bytes, *, filter_name: bytes | None = None, font: bytes = FONT,
              extra_font: bytes = FONT) -> Path:
    payload = content
    extra = b""
    if filter_name == b"FlateDecode":
        payload = zlib.compress(content)
    if filter_name is not None:
        extra = b" /Filter /" + filter_name
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
        b"<< /Length " + str(len(payload)).encode() + extra + b" >>\nstream\n" + payload + b"\nendstream",
        font,
        extra_font,
    ]
    body = bytearray(b"%PDF-1.4\n")
    for number, obj in enumerate(objects, start=1):
        body += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    body += b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"
    path.write_bytes(bytes(body))
    return path


def lines(path: Path) -> list:
    return [line["text"] for line in capture_pdf(path)["pages"][0]["lines"]]


class PdfTextCaptureTest(unittest.TestCase):
    def test_line_operators_and_inherited_resources(self) -> None:
        content = (b"BT /F1 10 Tf 12 TL 72 700 Td (one) Tj (two) Tj T* (three) Tj "
                   b"0 -12 Td (four) Tj 30 0 Td (+) Tj (five) ' 1 2 (six) \" ET")
        with TemporaryDirectory() as tmp:
            self.assertEqual(lines(write_pdf(Path(tmp) / "a.pdf", content)),
                             ["onetwo", "three", "four+", "five", "six"])

    def test_tj_word_space_threshold_and_escapes(self) -> None:
        content = b"BT /F1 10 Tf [(a) -249 (b) -250 (c) 120 (\\(d\\)\\\\\\101)] TJ ET"
        with TemporaryDirectory() as tmp:
            self.assertEqual(lines(write_pdf(Path(tmp) / "a.pdf", content)), ["ab c(d)\\A"])

    def test_each_bt_and_tm_change_start_a_line(self) -> None:
        content = (b"BT /F1 10 Tf 1 0 0 1 72 700 Tm (x) Tj 1 0 0 1 90 700 Tm (y) Tj "
                   b"1 0 0 1 72 680 Tm (z) Tj ET BT /F1 10 Tf (w) Tj ET")
        with TemporaryDirectory() as tmp:
            self.assertEqual(lines(write_pdf(Path(tmp) / "a.pdf", content)), ["xy", "z", "w"])

    def test_flate_content_is_read(self) -> None:
        with TemporaryDirectory() as tmp:
            path = write_pdf(Path(tmp) / "a.pdf", b"BT /F1 10 Tf (packed) Tj ET", filter_name=b"FlateDecode")
            self.assertEqual(lines(path), ["packed"])

    def test_other_filter_leaves_page_not_established(self) -> None:
        with TemporaryDirectory() as tmp:
            path = write_pdf(Path(tmp) / "a.pdf", b"BT /F1 10 Tf (x) Tj ET", filter_name=b"LZWDecode")
            page = capture_pdf(path)["pages"][0]
        self.assertEqual(page["status"], "not established")
        self.assertEqual(page["lines"], [])

    def test_composite_font_without_tounicode_abstains(self) -> None:
        font = b"<< /Type /Font /Subtype /Type0 /BaseFont /X /Encoding /Identity-H >>"
        with TemporaryDirectory() as tmp:
            capture = capture_pdf(write_pdf(Path(tmp) / "a.pdf", b"BT /F1 10 Tf <00410042> Tj ET", font=font))
        self.assertEqual([line["text"] for line in capture["pages"][0]["lines"]], [None])
        self.assertEqual(capture["counts"]["lines_not_established"], 1)

    def test_winansi_bytes_decode_as_cp1252(self) -> None:
        with TemporaryDirectory() as tmp:
            self.assertEqual(lines(write_pdf(Path(tmp) / "a.pdf", b"BT /F1 10 Tf (21 \\260C \\200) Tj ET")),
                             ["21 \u00b0C \u20ac"])

    def test_not_a_pdf_and_object_streams_are_refused(self) -> None:
        with TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.pdf"
            bad.write_bytes(b"PK\x03\x04 not a pdf")
            with self.assertRaises(ValueError):
                capture_pdf(bad)
            objstm = Path(tmp) / "objstm.pdf"
            objstm.write_bytes(b"%PDF-1.5\n1 0 obj\n<< /Type /ObjStm /N 1 /First 4 /Length 3 >>\nstream\nabc\n"
                               b"endstream\nendobj\n%%EOF\n")
            with self.assertRaises(ValueError):
                capture_pdf(objstm)

    def test_coverage_declares_lane_and_losses(self) -> None:
        with TemporaryDirectory() as tmp:
            capture = capture_pdf(write_pdf(Path(tmp) / "a.pdf", b"BT /F1 10 Tf (x) Tj ET"),
                                  corpus_root=tmp)
        self.assertEqual(capture["coverage"]["lane"], LANE)
        self.assertEqual(capture["coverage"]["known_loss"], list(KNOWN_LOSS))
        self.assertEqual(capture["source"]["corpus_relative_path"], "a.pdf")
        self.assertEqual(len(capture["source"]["sha256"]), 64)

    def test_cli_prints_json_without_host_path(self) -> None:
        with TemporaryDirectory() as tmp:
            path = write_pdf(Path(tmp) / "a.pdf", b"BT /F1 10 Tf (x) Tj ET")
            completed = subprocess.run([sys.executable, str(RESOURCE), str(path)],
                                       check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(completed.stdout)["pages"][0]["lines"][0]["text"], "x")
        self.assertNotIn(tmp, completed.stdout)

    def test_q_and_Q_restore_the_selected_font(self) -> None:
        content = b"BT /F1 10 Tf (a) Tj ET q BT /F2 10 Tf (b) Tj ET Q BT (c) Tj ET"
        with TemporaryDirectory() as tmp:
            path = write_pdf(Path(tmp) / "a.pdf", content, extra_font=b"<< /Type /Font /Subtype /Type0 /BaseFont /X /Encoding /Identity-H >>")
            self.assertEqual(lines(path), ["a", None, "c"])

    def test_text_that_looks_like_an_object_does_not_replace_one(self) -> None:
        with TemporaryDirectory() as tmp:
            path = write_pdf(Path(tmp) / "a.pdf", b"BT /F1 10 Tf (Example: 1 0 obj 42 endobj) Tj ET")
            self.assertEqual(lines(path), ["Example: 1 0 obj 42 endobj"])

    def test_unsupported_simple_encodings_abstain(self) -> None:
        for font in (b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /MacRomanEncoding >>",
                     b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding "
                     b"<< /Differences [1 /g1] >> >>",
                     b"<< /Type /Font /Subtype /Type3 /FontMatrix [0.001 0 0 0.001 0 0] >>"):
            with self.subTest(font=font), TemporaryDirectory() as tmp:
                self.assertEqual(lines(write_pdf(Path(tmp) / "a.pdf", b"BT /F1 10 Tf (caf\\216) Tj ET", font=font)),
                                 [None])


if __name__ == "__main__":
    unittest.main()
