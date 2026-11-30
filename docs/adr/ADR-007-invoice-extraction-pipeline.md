# ADR-007: Invoice extraction pipeline

- **Status:** Proposed (spike PNX-010, 29 Nov 2026). For supervisor review.
- **Requirements:** REQ-IVP-01 to 17, PERF-03 (draft ready ≤ 90 s), SRS 2.5 (local AI only).
- **Evidence:** `ai/spike/` (code). Photos and outputs stay outside Git in
  `ai/datasets/invoices/` and `D:\7th semester\FYP\Invoices_Test_Train`.

## Decision (proposed)

Use **Route C: image clean-up → Tesseract 5 OCR → rule-based row parser**. The LLM is **not** on
the critical path. Every draft goes to the pharmacist's verification screen, as the SRS requires.

The LLM is kept behind the existing adapter as an *optional* helper for header fields, for
pharmacies whose server has a GPU. It never writes whole invoices on a CPU-only machine.

## Context

The development and demo machine is an Intel Core i5-1135G7 laptop (8 threads, 16 GB RAM, no
dedicated GPU). The test set is 18 real phone photos: WhatsApp-compressed (1204×1600) Pakistani
distributor invoices from Premier Sales, UDL Distribution, Al Qamar and others, plus one
handwritten order form. Some were photographed sideways or upside down, on patterned cloth, with
handwritten ticks and "Posted" stamps.

## Options measured

| Route | Pipeline | Time (one 12-line invoice) | Result on the Premier Sales invoice |
| --- | --- | --- | --- |
| A | OCR → local text LLM (qwen2.5:3b) writes JSON | **237 s** (LLM 222 s) | 12/12 lines, but batch numbers put in quantity; no batch, expiry or rate; invented invoice date |
| B | Photo → local vision LLM (qwen2.5vl:3b) | **510 s** | 7 "lines" (2 were company headings); no batch, expiry or rate; quantities wrong; invoice number read correctly |
| **C** | **OCR → rules (pattern + arithmetic)** | **~10 s** (OCR ~5–10 s, parsing < 5 ms) | Batch+expiry 9/12, qty/rate/amount 4/12 fully, every miss flagged; no invented values |

Why A and B fail on this hardware: generation runs at **6 tokens/s** on the CPU. A 12-line invoice
needs about 800 tokens of JSON, so about 130–220 s, and a 3B model still confuses the columns.
The vision model also has to encode the image first (510 s in total). Larger models would be slower still.

## What the spike changed in the OCR stage (all measured on the 18 photos)

| Change | Effect |
| --- | --- |
| Tesseract 5 instead of RapidOCR (PP-OCRv4) | RapidOCR merged columns and dropped spaces (`PN231103/202812140.00…`); Tesseract kept word boxes; 0.4 s vs 4.6 s on a test page |
| Paper-colour page crop (fallback when edge detection fails) | Page found on 16/18 photos (was 0/18 on patterned backgrounds) |
| Orientation: Tesseract OSD, verified by an OCR comparison | 7/18 photos needed rotating (two upside down); UDL invoice confidence 0.28 → 0.72 |
| Upscale to ~2400 px, plain grayscale | Biggest single gain; CLAHE contrast and adaptive thresholding made Tesseract *worse* |
| Use Tesseract's own line ids (not y-position grouping) | Curved paper had merged 7 rows into one 694-character line; now 12/12 rows complete |
| **Mean OCR confidence, 18 photos** | **0.37 → 0.54** |

## Rules that make Route C supplier-independent

1. **Batch + expiry** pattern: `262144 /6-28`, `265P316/8-31`, `264D020 Apr-2028`. The slash is
   often read as `1` or `7`, so a month above 12 is corrected (`16-28` → `6-28`) and *flagged*.
2. **Quantity, rate and amount** are the three numbers in the row where quantity × rate ≈ amount.
   This finds the columns on any layout, and when no such triple exists it raises the
   REQ-IVP-07 sanity flag.
3. Lines that fail a rule are kept and **flagged for the pharmacist**, never silently fixed.

## Consequences

- PERF-03 is met with a wide margin (~10 s instead of a 90 s budget) and runs fully offline.
- Accuracy depends on photo quality, so the **capture screen (PNX-051) must guide the user**:
  - a dark, plain background
  - the whole page in the frame
  - no flash glare
  - full-resolution capture (not WhatsApp-forwarded)
- Next build tickets: PNX-053 (pre-processing, from `spike/preprocess.py`), PNX-054 (Tesseract
  OCR adapter), PNX-055 (row parser and header rules instead of LLM extraction), PNX-056 (catalogue
  matching), PNX-064 (accuracy harness, from `spike/score.py`).
- Open items:
  1. **Truth labelling:** correct the draft truth JSON for the dev set, then report field-level
     accuracy (SRS 5.4).
  2. Tune the row parser on the other suppliers.
  3. Header fields (supplier, invoice number, date, totals) by rules plus supplier-name matching.

## Addendum (30 Nov 2026): RapidOCR added, best reading per page

**Why.** Real use showed Tesseract losing the lower half of tables on bent or angled phone
photos: rows tilt progressively down the page and Tesseract splits each row into pieces.
Tuning (full resolution, band-wise dewarp, other page-segmentation modes, slant-following row
grouping) moved complete rows only from 25 to 32 across five real invoices.

**Change.** `BestOf` runs Tesseract and RapidOCR (PP-OCRv4 on ONNX Runtime, CPU, offline) on the
same cleaned page and keeps the reading with more complete invoice rows (batch + quantity), as
the rule parser sees them. RapidOCR returns a box per character, so words are split at real
gaps (`1 AAA076`, not `1AAA076`), and its text segments are chained into rows by following each
segment's own slope.

| Invoice (complete rows) | Tesseract | Best of both |
|---|---|---|
| Muller & Phipps, bent page (17 products) | 10 | 17 |
| Premier | 11 | 12 |
| Al Qamar p1 | 2 | 7 |
| Lupin | 1 | 3 |
| Al Qamar, 4 pages, low-res | 7 | 14 |
| **Total** | **31** | **53** |

**Cost.** About 10-25 s per page instead of 8-15 s (background task); API image grows by the ONNX
runtime and models. Tesseract stays as fallback and for page orientation. The rule parser and
the human review step are unchanged; the LLM remains off the critical path.

**Product matching (same date).** Matching scores the whole brand name against the line (not
"brand appears inside the text", which matched FEXOLIS to "Fexo" at 80%), undoes OCR letter and
digit swaps, checks strength and dosage form, and keeps the two strongest different medicines
as suggestions. Lines below 85% (setting `invoices.match_threshold`), or with a near-equal
different medicine, are flagged for the reviewer.
