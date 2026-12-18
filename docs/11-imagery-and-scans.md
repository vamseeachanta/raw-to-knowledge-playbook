# Imagery & Scanned Documents: Describing What Can't Be Parsed

The raw archive contains sources with **no text layer at all**: photographs
(site/facility/equipment evidence, survey imagery) and scanned documents
(legacy reports, drawings, faxed standards). These are the inverse of every
other lane: extraction cannot *copy* anything — it must **describe**, and a
description is an interpretation, not source data. That distinction drives
everything below.

## The trust inversion

| Lane | Extraction output | Trust class |
|---|---|---|
| Born-digital PDF / Office / CSV | Copied content (deterministic) | Faithful by construction; values still verified |
| Scanned document | OCR text | **Interpretation** — character-level guesses |
| Photograph | Vision-generated description | **Interpretation** — model's reading of a scene |

So while other lanes mark *parsed structure* provisional, this lane marks
the *entire extraction* as interpretation. Frontmatter must say so
(`extraction_policy: described` / `ocr-interpreted`), and downstream
consumers must never cite a description as if it were the source.

## 1. Photographs (the description lane)

A photo's value is rarely the pixels — it's the **claim the photo
evidences**, anchored in metadata. Ingestion therefore produces a
*description record*, not just a caption:

```yaml
---
source_image: <archive filename>          # raw file stays off-repo
source_token: <opaque reference>          # the file's hash stays in the private record
captured: <date/time>
captured_basis: <exif | log | document | estimated | unknown>
utc_offset: <+hh:mm, or unknown>          # EXIF date alone has no time zone
location_camera: <where the photo was taken, if known>
location_shown: <what place or item the photo shows>
location_basis: <exif | log | document | estimated | unknown>
capture_context: <who/why, if known>
scale_in_frame: <yes | no>
series_id: <subject key, if part of a dated series>
copied_from: <earlier record and year, if the photo is reused>
extraction_policy: described
described_by: <model + date>
---
description: >
  <what is visibly present — objects, conditions, text legible in frame>
claims:
  - id: c1
    text: <one fact: "rust on the lower flange of the left beam">
    kind: <observation | inference>
    check: <supported | not_supported | cannot_tell>
    checked_by: <second reader + date>
legible_text: ["<any text readable in the image, transcribed verbatim>"]
uncertain: ["<what the describer could not determine>"]
```

No published standard was found that fixes a field list for photo
*descriptions*. The fields above borrow from capture-side practice. Evidence
photographers record item, date and photographer
([SWGDE 18-P-001](https://www.swgde.org/documents/published-complete-listing/18-p-001-guidelines-for-evidence-photography-in-a-controlled-setting/)).
IPTC keeps the place shown apart from the place the camera stood
([IPTC Photo Metadata](https://iptc.org/std/photometadata/specification/IPTC-PhotoMetadata)).
One state bridge-inspection guide requires a reused photo to carry its original
year and a note on whether the condition has changed
([Wisconsin DOT, 2026](https://wisconsindot.gov/dtsdManuals/strct/inspection/Inspection%20Photo%20Best%20Practices%20Guidelines%202026.pdf)).
ASTM E2825, often cited for photo evidence, covers image processing, not
description.

Rules (carried over from adjacent verified practice):

- **Describe falsifiably.** "Equipment appears damaged" is unreviewable;
  "paint loss and surface rust across ~30% of the visible beam flange" can
  be checked against the image. The same specific-evidence rule that
  settles conflicting table verdicts (GP-10) applies to descriptions.
- **Separate observation from inference.** What is *in frame* vs what it
  *implies* are different fields; inference goes into analysis pages, not
  the description record.
- **Transcribe legible in-image text verbatim** (nameplates, signage,
  gauges) — it's the only deterministically checkable part of the record.
- **Timelines beat single images.** For condition/evidence use cases, the
  asset is a *dated series* (same subject, repeated capture); a description
  record per frame plus a series index. Review what already exists in the
  archive before capturing or ingesting new imagery — duplication wastes
  both capture and description effort.
- **Tables/figures photographed or pasted as images** (in decks, in field
  reports) route here too — same as PDF figure handling: caption/describe,
  queue for the vision lane, never pretend a pixel table is data.

### Verification: check claims, do not compare descriptions

**Two descriptions that agree are not proof.** Models tend to make the same
mistakes. On one multiple-choice test in a study of language models, two models
that were both wrong gave the same wrong answer about 60% of the time, against
33% by chance ([arXiv 2506.07962](https://arxiv.org/abs/2506.07962); text
questions, not images).

A mostly right description can still hold a false statement. In one 2023 test,
the best model named few objects that were not there, yet 30.7% of its
descriptions contained at least one
([AMBER](https://arxiv.org/abs/2311.07397)). Current models are probably
better. No rate was found for engineering photos, so measure your own.

The check that published work supports is to split the description into single
facts and test each one against the image
([FActScore](https://arxiv.org/abs/2305.14251) for text,
[FaithScore](https://arxiv.org/abs/2311.01477) for images):

1. Split the description into claims, one fact each.
2. Give a second reader the image and one claim, without the description. Ask
   for `supported`, `not_supported` or `cannot_tell`.
3. Publish only `supported` claims. Keep the others in the record, marked.
4. A person checks every claim that bears on safety or cost, plus a random
   sample of the rest. The same person notes what both readers missed, because
   claim checking cannot find omissions.
5. Report the share of claims supported, per batch.

Claims that conflict get the GP-10 treatment.

### File integrity and duplicates

- **Hash the original before anything touches it,** and keep the hash in the
  private record ([doc 07](07-data-governance.md)). A hash proves that a copy
  matches the original. It does not prove that the scene is true
  ([SWGDE 18-I-001](https://www.swgde.org/documents/published-complete-listing/18-i-001-best-practices-for-image-authentication/)).
- **To show that a set existed by a certain date,** put the file hashes in one
  manifest and time-stamp the manifest
  ([RFC 3161](https://www.rfc-editor.org/rfc/rfc3161)). This proves existence
  from the stamp onward, not the capture date. Signed camera metadata (C2PA)
  needs a signer at capture, so it does not help an existing archive.
- **EXIF can be missing or altered.** When it is missing, take the date and
  place from a log, report or folder record and say so in the `_basis` fields.
  Do not let a model guess a location from the picture: one purpose-built model
  placed only 40% of street-view locations within 25 km
  ([PIGEON](https://arxiv.org/abs/2307.05845)).
- **Perceptual hashes find copies, not repeat visits.** There is no general
  distance limit. ImageHash publishes none, and the limit Meta recommends for
  PDQ (31 of 256 bits) does not carry over to a 64-bit hash. Set the limit on
  labelled pairs from your own archive.
- **Never drop a near-duplicate from a dated series.** The common perceptual
  hashes ignore colour, so early rust or paint loss may not change them. Merge
  only when the capture time also matches; otherwise link the frames.

## 2. Scanned documents (the OCR lane)

A scan is a photograph of a document. The pipeline:

1. **Detect** — the word-count gate (GP-04) catches image-only PDFs;
   route them here instead of letting them paginate noise into the wiki
   (a 73-page garbage ingest taught this).
2. **Decide depth by value** — most scans deserve L0 (metadata stub +
   source pointer). OCR is spent only on documents whose content justifies
   interpretation-grade text.
3. **OCR with explicit trust labeling** — output is L1-equivalent text
   marked `ocr-interpreted`, never `raw-extracted`. Declare an
   `extraction_estimate` before and record `extraction_yield` after (the
   estimate/yield pair is how shallow extraction gets caught).
4. **Tables in scans are the worst case** — OCR'd tables combine every
   class-A defect (digit substitution, row collapse, column drift) with no
   deterministic fallback. They enter the verification queue like any other
   table, but expect rejection rates far above born-digital sources. For a
   high-value scanned table, consider manual digitization with vision
   verification. No independent study was found that compares its cost with OCR
   repair, so time both on a few tables before choosing.
5. **Engineering drawings** are imagery, not documents: describe the
   drawing (title block, revision, what it depicts), don't OCR the field of
   the sheet. Find the title block first, then read only that crop. Check the
   drawing number and revision character by character: published title-block
   results count small spelling differences as correct, so they do not show
   exact copying.

### What the evidence supports (checked 2026-12)

No published benchmark was found for engineering scans with tables, drawings
and mixed orientation. The results below come from other kinds of document.
They guide a pilot; they do not replace one.

| Question | Finding | What to do |
|---|---|---|
| Which engine? | On old scans every system is weak: the best of those tested passed 50% of checks, against 83% overall ([olmOCR-Bench](https://arxiv.org/abs/2510.19817), run by the olmOCR authors) | Keep all OCR text as interpretation |
| Rotated pages | Tesseract failed almost completely on text rotated by 270° (error 0.97 on a 0 to 1 scale) and PaddleOCR did much better (0.29) ([OmniDocBench](https://github.com/opendatalab/OmniDocBench); a small sample of 58 text blocks, Chinese and English) | Detect and correct orientation before OCR |
| Resolution | Tesseract's own guide says at least 300 DPI ([guide](https://github.com/tesseract-ocr/tessdoc/blob/main/ImproveQuality.md)) | Scan at 300 DPI or more. Enlarging a poor scan can suit the engine better but cannot restore lost detail |
| Clean-up steps | In one controlled Tesseract study, converting to black and white gave no overall gain; a bilateral filter and morphological opening helped ([arXiv 2311.15740](https://arxiv.org/abs/2311.15740), historical documents) | Do not binarize by default. Keep a step only if it lowers error on your own sample |
| Blur limit | Blur scores follow Tesseract's error rate, but no validated cut-off was found ([arXiv 2511.13523](https://arxiv.org/abs/2511.13523)) | Set the Laplacian limit on your own scans. Use it to sort work, not to certify quality |
| Title blocks | Finding the block and then reading it recovered 86% of field names, and 95% of the values under those names, on 50 building drawings, scored with approximate matching ([arXiv 2504.08645](https://arxiv.org/abs/2504.08645)) | Use the two-step method. Verify numbers and revisions exactly |

### Can OCR confidence decide what is verified?

**No, not by itself.** An early Tesseract study found no confidence limit that
gave more than about 95% correct words
([arXiv 0907.0418](https://arxiv.org/abs/0907.0418), 2009).
Newer engines differ widely in how well confidence matches real accuracy
([arXiv 2409.04117](https://arxiv.org/abs/2409.04117), receipts and forms).

Use three labels:

| Label | Meaning | How it is reached |
|---|---|---|
| `ocr-interpreted` | OCR text, not checked | Every OCR output starts here. Store engine, version and confidence with it |
| `ocr-interpreted`, `review_priority: high` | Likely wrong | Low confidence, failed checksum or total, or a failed structure check |
| `verified` | Checked against the page image | Only through the [doc 03](03-verification-playbook.md) check |

Confidence may move an item up the review list. It may skip review only after
you label a sample of the same document class, choose a limit that meets a
stated error rate, and test that limit on a second sample.

## Excel, one more split (cross-reference)

The same describe-vs-extract logic clarifies the Excel population
([doc 09](09-office-formats.md)):

| Variant | Nature | Lane |
|---|---|---|
| **Data Excel** (exports, logs, datasets) | Born-structured content | Parse like delimited data ([doc 10](10-structured-data-and-model-files.md)): dialect/layout probing, convention sidecar |
| **Calculation Excel** (engineering workbooks) | Live logic | Formula graph → code with round-trip traceability (doc 09) |
| **Excel-as-canvas** (pasted screenshots, image-heavy sheets) | Imagery in a spreadsheet skin | This lane: describe, don't parse |

Classify by *scanned structure* (formula density, image count, function
mix), not by filename — names lie (failure D4).
