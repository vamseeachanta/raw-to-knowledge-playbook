# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""List what a plain text extract of a .docx or .pptx would miss, and read native chart data.

It reads the ZIP container directly (GP-48), so it needs no Office library and no vision model.

    uv run office_census.py report.docx     # print the census as JSON
    uv run office_census.py deck.pptx
    uv run office_census.py --check         # build two synthetic files and assert the results
"""
import argparse
import io
import json
import re
import sys
import zipfile
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
DIAGRAM_URI = "http://schemas.openxmlformats.org/drawingml/2006/diagram"


def text_of(node, tag):
    return "".join(t.text or "" for t in node.iter(tag))


def census_docx(package):
    names = package.namelist()
    body = ET.fromstring(package.read("word/document.xml"))
    direct = "".join(text_of(run, W + "t") for para in body.iter(W + "p")
                     for child in para if child.tag in (W + "r", W + "hyperlink")
                     for run in ([child] if child.tag == W + "r" else child.iter(W + "r")))
    all_text = text_of(body, W + "t")
    fields = [i.text.split()[0].upper() for i in body.iter(W + "instrText") if i.text and i.text.strip()]
    fields += [f.get(W + "instr", "").split()[0].upper() for f in body.iter(W + "fldSimple") if f.get(W + "instr", "").split()]
    comments = [n for n in names if re.fullmatch(r"word/comments\.xml", n)]
    return {
        "kind": "docx",
        "chars_all_text": len(all_text),
        "chars_direct_runs_only": len(direct),
        "insertions": [{"author": i.get(W + "author"), "date": i.get(W + "date"), "text": text_of(i, W + "t")}
                       for i in body.iter(W + "ins") if text_of(i, W + "t")],
        "deletions": [{"author": d.get(W + "author"), "date": d.get(W + "date"), "text": text_of(d, W + "delText")}
                      for d in body.iter(W + "del") if text_of(d, W + "delText")],
        "comments": [{"author": c.get(W + "author"), "text": text_of(c, W + "t")}
                     for n in comments for c in ET.fromstring(package.read(n)).iter(W + "comment")],
        "content_controls": sum(1 for _ in body.iter(W + "sdt")),
        "numbered_paragraphs_direct": sum(1 for para in body.iter(W + "p") if para.find(f"{W}pPr/{W}numPr") is not None),
        "fields": {name: fields.count(name) for name in sorted(set(fields))},
        "embedded_files": [n for n in names if n.startswith("word/embeddings/")],
    }


def points(series, role):
    """Cached points of c:cat, c:val, c:xVal or c:yVal, in index order."""
    found = {}
    for node in series.findall(C + role):
        for pt in node.iter(C + "pt"):
            found[int(pt.get("idx"))] = pt.findtext(C + "v")
    return found


def read_chart(package, name):
    root = ET.fromstring(package.read(name))
    folder, _, file = name.rpartition("/")
    rels = f"{folder}/_rels/{file}.rels"
    source = "cache only"
    if rels in package.namelist() and root.find(C + "externalData") is not None:
        for rel in ET.fromstring(package.read(rels)).iter(REL + "Relationship"):
            if rel.get("Id") == next(iter(root.find(C + "externalData").attrib.values()), None):
                source = "linked file" if rel.get("TargetMode") == "External" else "embedded workbook"
    plot = root.find(f".//{C}plotArea")
    series = []
    for ser in root.iter(C + "ser"):
        x = points(ser, "cat") or points(ser, "xVal")
        y = points(ser, "val") or points(ser, "yVal")
        series.append({"name": "".join(v.text or "" for v in ser.findall(f"{C}tx//{C}v")),
                       "rows": [[x.get(i), y.get(i)] for i in sorted(set(x) | set(y))]})
    return {"part": name, "types": [n.tag[len(C):] for n in plot if n.tag.endswith("Chart")] if plot is not None else [],
            "data_source": source, "series": series}


def census_pptx(package):
    names = package.namelist()
    slides = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                    key=lambda n: int(re.search(r"\d+", n.rsplit("/", 1)[1]).group()))
    per_slide = []
    for name in slides:
        root = ET.fromstring(package.read(name))
        per_slide.append({
            "part": name, "hidden": root.get("show") == "0", "chars": len(text_of(root, A + "t")),
            "pictures": sum(1 for _ in root.iter(P + "pic")), "groups": sum(1 for _ in root.iter(P + "grpSp")),
            "native_tables": sum(1 for _ in root.iter(A + "tbl")),
            "smartart": sum(1 for g in root.iter(A + "graphicData") if g.get("uri") == DIAGRAM_URI),
            "alternate_content": sum(1 for _ in root.iter(MC + "AlternateContent"))})
    notes = {}
    for name in names:
        if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", name):
            root = ET.fromstring(package.read(name))
            body = [s for s in root.iter(P + "sp") if (ph := s.find(f".//{P}ph")) is not None and ph.get("type") == "body"]
            text = " ".join(text_of(s, A + "t") for s in body).strip()
            if text:
                notes[name] = text
    return {"kind": "pptx", "slides": per_slide, "speaker_notes": notes,
            "smartart_text": {n: text_of(ET.fromstring(package.read(n)), A + "t")
                              for n in names if re.fullmatch(r"ppt/diagrams/data\d+\.xml", n)},
            "charts": [read_chart(package, n) for n in names if re.fullmatch(r"ppt/charts/chart\d+\.xml", n)]}


def census(source):
    with zipfile.ZipFile(source) as package:
        if "word/document.xml" in package.namelist():
            return census_docx(package)
        if "ppt/presentation.xml" in package.namelist():
            return census_pptx(package)
        raise ValueError("not a .docx or .pptx package")


def make_package(parts):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as package:
        for name, text in parts.items():
            package.writestr(name, text)
    buffer.seek(0)
    return buffer


def sample_docx():
    ns = f'xmlns:w="{W[1:-1]}"'
    return make_package({
        "word/document.xml": f"""<w:document {ns}><w:body>
          <w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>Scope</w:t></w:r></w:p>
          <w:p><w:r><w:t>Wall thickness is </w:t></w:r><w:del w:author="R1" w:date="2026-01-02T00:00:00Z"><w:r>
            <w:delText>12</w:delText></w:r></w:del><w:ins w:author="R1" w:date="2026-01-02T00:00:00Z"><w:r>
            <w:t>14</w:t></w:r></w:ins><w:r><w:t> mm.</w:t></w:r></w:p>
          <w:p><w:r><w:t>See clause </w:t></w:r><w:r><w:instrText> REF _Ref1 \\r </w:instrText></w:r><w:r><w:t>3.2</w:t></w:r></w:p>
          <w:p><w:sdt><w:sdtContent><w:r><w:t>Rev B</w:t></w:r></w:sdtContent></w:sdt></w:p>
          </w:body></w:document>""",
        "word/comments.xml": f'<w:comments {ns}><w:comment w:author="R2"><w:p><w:r><w:t>Why 14?</w:t></w:r></w:p></w:comment></w:comments>',
        "word/embeddings/sheet1.xlsx": "placeholder"})


def sample_pptx():
    ns = f'xmlns:a="{A[1:-1]}" xmlns:p="{P[1:-1]}" xmlns:mc="{MC[1:-1]}"'
    rel_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    cache = lambda values: "".join(f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>' for i, v in enumerate(values))  # noqa: E731
    return make_package({
        "ppt/presentation.xml": f"<p:presentation {ns}/>",
        "ppt/slides/slide1.xml": f"""<p:sld {ns}><p:sp><a:t>Result</a:t></p:sp><p:grpSp><p:pic/></p:grpSp>
          <a:graphicData uri="{DIAGRAM_URI}"/><mc:AlternateContent/></p:sld>""",
        "ppt/notesSlides/notesSlide1.xml": f"""<p:notes {ns}><p:sp><p:ph type="body"/><a:t>Peak is at 8 s.</a:t></p:sp>
          <p:sp><p:ph type="sldNum"/><a:t>1</a:t></p:sp></p:notes>""",
        "ppt/diagrams/data1.xml": f"<d {ns}><a:t>Inspect</a:t><a:t>Repair</a:t></d>",
        "ppt/charts/chart1.xml": f"""<c:chartSpace xmlns:c="{C[1:-1]}" xmlns:r="{rel_ns}"><c:chart><c:plotArea><c:lineChart><c:ser>
          <c:tx><c:strRef><c:strCache><c:pt idx="0"><c:v>Heave</c:v></c:pt></c:strCache></c:strRef></c:tx>
          <c:cat><c:numRef><c:numCache>{cache([6, 8, 10])}</c:numCache></c:numRef></c:cat>
          <c:val><c:numRef><c:numCache>{cache([0.4, 1.3, 1.0])}</c:numCache></c:numRef></c:val></c:ser></c:lineChart>
          </c:plotArea></c:chart><c:externalData r:id="rId1"/></c:chartSpace>""",
        "ppt/charts/_rels/chart1.xml.rels": f"""<Relationships xmlns="{REL[1:-1]}"><Relationship Id="rId1"
          TargetMode="External" Target="file:///gone.xlsx"/></Relationships>"""})


def check():
    doc = census(sample_docx())
    assert [i["text"] for i in doc["insertions"]] == ["14"] and [d["text"] for d in doc["deletions"]] == ["12"]
    assert doc["chars_all_text"] - doc["chars_direct_runs_only"] == len("14") + len("Rev B"), doc
    assert doc["comments"] == [{"author": "R2", "text": "Why 14?"}]
    assert doc["fields"] == {"REF": 1} and doc["numbered_paragraphs_direct"] == 1 and doc["content_controls"] == 1
    assert doc["embedded_files"] == ["word/embeddings/sheet1.xlsx"]
    deck = census(sample_pptx())
    assert deck["speaker_notes"] == {"ppt/notesSlides/notesSlide1.xml": "Peak is at 8 s."}
    slide = deck["slides"][0]
    assert (slide["pictures"], slide["groups"], slide["smartart"], slide["alternate_content"]) == (1, 1, 1, 1)
    assert deck["smartart_text"] == {"ppt/diagrams/data1.xml": "InspectRepair"}
    chart = deck["charts"][0]
    assert chart["data_source"] == "linked file" and chart["types"] == ["lineChart"]
    assert chart["series"] == [{"name": "Heave", "rows": [["6", "0.4"], ["8", "1.3"], ["10", "1.0"]]}]
    print("PASS: census finds every planted item, and chart values match")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", nargs="?")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        check()
    elif args.file:
        print(json.dumps(census(args.file), indent=2, ensure_ascii=False))
    else:
        parser.error("give a file or --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
