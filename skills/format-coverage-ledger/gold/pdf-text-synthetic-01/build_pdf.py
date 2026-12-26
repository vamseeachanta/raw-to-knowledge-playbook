"""Write the synthetic gold-case pdf pdf-text-synthetic-01 (issue #33).

The file is written object by object (ISO 32000-1:2008) with a classic
cross-reference table and fixed zlib settings, so the same bytes come out on
every run and no corpus file is needed. The values a reader takes from it are
listed by hand in ``expected.json``.

Page 1, uncompressed content, font F1 (Helvetica, WinAnsiEncoding):

1. "Pump test summary" by ``Tj``;
2. "Flow rate was 42.5 m3/h." by one ``TJ`` of three strings with kerning
   adjustments of 0 and -20 between them (kerning, not word spaces);
3. "Status: approved" by the ``'`` operator (next line, then show);
4. after ``T*``, "Pressure (bar): 12" by a ``TJ`` whose word spaces are
   adjustments of -300, with escaped parentheses in a literal string.

Page 2, FlateDecode content, a 1 x 1 image XObject drawn with ``Do`` (a figure,
counted and not read), then:

1. "Total stages: 2" in F1, placed by ``Tm``;
2. "TILE" in F2, a Type 3 font defined in the file: its four glyph procedures
   draw the letters T, I, L and E from filled rectangles, so the rendered
   shapes are fixed by this fixture, not by a substituted font. Codes 1 to 4
   select the glyphs through a ``/Differences`` encoding with the non-standard
   names g1 to g4, and the font has no ToUnicode CMap, so the file maps the
   codes to no character;
3. "Checked by QA at 21 °C" in F3, a composite font whose ToUnicode CMap maps
   two-byte codes 0x0020 to 0x007E onto the same ASCII characters (a
   ``bfrange``) and 0x0100 onto U+00B0, the degree sign (a ``bfchar``).

Usage: ``python3 build_pdf.py <out.pdf>``. Python 3 standard library only.
"""
from __future__ import annotations

import sys
import zlib
from pathlib import Path

PAGE1 = (
    b"BT\n/F1 12 Tf\n14 TL\n72 720 Td\n(Pump test summary) Tj\n"
    b"0 -18 Td\n[(Flow rate was ) 0 (42.5) -20 ( m3/h.)] TJ\n"
    b"(Status: approved) '\n"
    b"T*\n[(Pressure) -300 (\\(bar\\):) -300 (12)] TJ\nET\n"
)

#: Type 3 glyph procedures in a 1000-unit glyph space: d1 sets the width and
#: bounding box, then filled rectangles draw the letter.
GLYPHS = {
    "g1": b"700 0 0 0 700 1000 d1 0 900 700 100 re 300 0 100 900 re f",                         # T
    "g2": b"400 0 0 0 400 1000 d1 150 0 100 1000 re f",                                          # I
    "g3": b"600 0 0 0 600 1000 d1 0 0 100 1000 re 0 0 550 100 re f",                             # L
    "g4": b"600 0 0 0 600 1000 d1 0 0 100 1000 re 0 0 550 100 re 0 450 450 100 re 0 900 550 100 re f",  # E
}
CHECKED = "".join(f"{ord(ch):04X}" for ch in "Checked by QA at 21 ").encode("ascii") + b"01000043"

PAGE2 = (
    b"q 10 0 0 10 500 740 cm /Im1 Do Q\n"
    b"BT\n/F1 12 Tf\n1 0 0 1 72 720 Tm\n(Total stages: 2) Tj\n"
    b"/F2 24 Tf\n1 0 0 1 72 690 Tm\n(\\001\\002\\003\\004) Tj\n"
    b"/F3 12 Tf\n1 0 0 1 72 660 Tm\n<" + CHECKED + b"> Tj\nET\n"
)

TOUNICODE = (
    b"/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
    b"/CMapName /Synthetic-UCS def\n/CMapType 2 def\n"
    b"1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
    b"1 beginbfrange\n<0020> <007E> <0020>\nendbfrange\n"
    b"1 beginbfchar\n<0100> <00B0>\nendbfchar\n"
    b"endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n"
)


def _stream(dictionary: bytes, payload: bytes) -> bytes:
    return b"<< " + dictionary + b" /Length " + str(len(payload)).encode() + b" >>\nstream\n" + payload + b"\nendstream"


def build_pdf(out: str | Path) -> Path:
    """Write the gold-case pdf to ``out`` and return its path."""
    page2 = zlib.compress(PAGE2, 9)
    image = zlib.compress(b"\x80", 9)
    cid_font = (b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /SyntheticSans "
                b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
                b"/FontDescriptor 13 0 R /DW 600 >>")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R "
        b"/Resources << /Font << /F1 7 0 R >> >> >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 6 0 R "
        b"/Resources << /Font << /F1 7 0 R /F2 8 0 R /F3 9 0 R >> /XObject << /Im1 12 0 R >> >> >>",
        _stream(b"", PAGE1),
        _stream(b"/Filter /FlateDecode", page2),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type3 /FontBBox [0 0 700 1000] /FontMatrix [0.001 0 0 0.001 0 0] "
        b"/CharProcs << /g1 11 0 R /g2 15 0 R /g3 16 0 R /g4 17 0 R >> "
        b"/Encoding << /Type /Encoding /Differences [1 /g1 /g2 /g3 /g4] >> "
        b"/FirstChar 1 /LastChar 4 /Widths [700 400 600 600] /Resources << >> >>",
        b"<< /Type /Font /Subtype /Type0 /BaseFont /SyntheticSans /Encoding /Identity-H "
        b"/DescendantFonts [10 0 R] /ToUnicode 14 0 R >>",
        cid_font,
        _stream(b"", GLYPHS["g1"]),
        _stream(b"/Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray "
                b"/BitsPerComponent 8 /Filter /FlateDecode", image),
        b"<< /Type /FontDescriptor /FontName /SyntheticSans /Flags 32 /FontBBox [0 -200 1000 900] "
        b"/ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 >>",
        _stream(b"", TOUNICODE),
        _stream(b"", GLYPHS["g2"]),
        _stream(b"", GLYPHS["g3"]),
        _stream(b"", GLYPHS["g4"]),
    ]
    body = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(body))
        body += f"{number} 0 obj\n".encode() + content + b"\nendobj\n"
    xref = len(body)
    body += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        body += f"{offset:010d} 00000 n \n".encode()
    body += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path = Path(out)
    path.write_bytes(bytes(body))
    return path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: build_pdf.py <out.pdf>")
    print(build_pdf(sys.argv[1]))
