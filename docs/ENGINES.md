# OCR Engines — PaddleOCR vs Tesseract

DocuMind ships with **both** engines in the default Docker build. Here's how to choose.

## Quick comparison

| | **PaddleOCR (PP-OCRv4)** | **Tesseract** |
|---|---|---|
| Type | Deep learning (detection + recognition) | Classic ML (LSTM) |
| Accuracy on clean text | Excellent | Excellent |
| Complex layouts / tables | Heuristic word-grid only | ★★★ (needs word-grid heuristics) |
| Handwriting | Limited; not a handwriting-specific model | Poor |
| Languages | 80+ (incl. Hindi, Chinese, Arabic…) | 100+ (packs installed separately) |
| Speed (CPU) | Slower (model inference) | Fast |
| Install size | Large (~500 MB + models) | Small (~50 MB) |
| Offline | Yes (after first model download) | Yes |
| Best for | Reports, invoices with tables, multilingual, messy scans | Clean scans, forms, speed-critical batches |

## Modes in DocuMind

- **Auto** — native text if present → Paddle → Tesseract → RapidOCR. Best default.
- **PaddleOCR** — force Paddle (falls back gracefully if not installed).
- **Tesseract** — force Tesseract (falls back to RapidOCR if binary missing).
- **Compare Both** — run both, keep higher-confidence words per page. Use to audit accuracy.

## Languages

- Tesseract: install packs (`sudo apt install tesseract-ocr-hin` etc.) or use Docker image with `tesseract-ocr-eng` + add packs in Dockerfile.
- PaddleOCR: language is passed via `lang` param (`en`, `hi`, `ch`, `ar`…); UI language codes are auto-mapped.

## Tips for best results

1. **300 DPI** is the sweet spot. Use 400 for small fonts / faint scans.
2. Enable **Deskew + Denoise** for scanned documents; enable **Binarize** for very faint text.
3. For tables: use **Extract tables ON** and prefer PDFs with ruled lines (pdfplumber path).
4. If a scanned page returns little text, try the other engine — Compare mode shows both confidences.

## RapidOCR fallback

`rapidocr-onnxruntime` is bundled so the app still OCRs scanned images in minimal environments (e.g. CI, no Tesseract binary). It's English/Chinese-focused — install Tesseract/Paddle for full language coverage.
