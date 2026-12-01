# Architecture

## Overview

DocuMind OCR Studio is a single-container web app:

- **Frontend:** React 18 + Vite (static build served by FastAPI in production)
- **Backend:** FastAPI + Uvicorn (Python 3.11)
- **Storage:** Local filesystem `data/jobs/<id>/` (uploads, `result.json`, exports)
- **Jobs:** In-memory store + background threads (no queue needed for local single-user use; swap for Celery/Redis to scale)

## Pipeline

```
PDF/Image ──► PyMuPDF render @ DPI ──► OpenCV preprocess ──► OCR engine ──► Layout ──► Tables ──► Export
                (fitz)                deskew/denoise/        Paddle/Tesseract/   blocks in      pdfplumber +
                                      binarize/autocontrast  Rapid/Native        reading order  OCR word-grid
```

### 1. Render (PyMuPDF)
Each page is rasterised at the chosen DPI (200/300/400). Native text layer is extracted in parallel via `page.get_text("words")`.

### 2. Preprocess (`services/preprocessor.py`)
OCRmyPDF-inspired: grayscale → deskew (minAreaRect angle) → fastNlMeans denoise → adaptive threshold (optional) → autocontrast. PIL fallback if OpenCV missing.

### 3. OCR (`services/ocr_engine.py`)
| Engine | When used | Notes |
|---|---|---|
| Native | Digital PDFs with text layer | Instant (confidence is a placeholder, not a measured score) |
| PaddleOCR | `paddle` or `auto` (preferred) | PP-OCRv4, `use_angle_cls=True`, models cached on first run |
| Tesseract | `tesseract` or `auto` fallback | `--oem 3 --psm 6`, `image_to_data` for word boxes + confidence |
| RapidOCR (ONNX) | Fallback when no Tesseract binary | Lightweight, no system deps |
| Compare (`both`) | Runs Tesseract + Paddle, keeps best-confidence per page | Shows both scores in warnings |

`pick_engine()` implements Auto logic: native if ≥120 chars/page, else Paddle → Tesseract → Rapid → Native.

### 4. Layout (`services/layout.py`)
Docling/MinerU-inspired, no ML required:
- Words → lines (Y-overlap clustering) → blocks (merge paragraph lines)
- Classify: heading (short/ALL-CAPS/top-of-page/keyword), list (bullet/number regex), caption (`Table N`/`Figure N`), paragraph
- Reading order: top-to-bottom, left-to-right

### 5. Tables (`services/table_extractor.py`)
img2table / Smart-OCR-Table-Extractor inspired:
1. **pdfplumber** vector tables (ruled lines) — 95% confidence
2. **OCR word-grid** — consecutive lines with ≥3 X-gap-separated cells → table (72% confidence)
3. Header detection (first-row heuristic), dedupe, rectangular padding

### 6. Export (`services/exporter.py`)
| Format | Implementation |
|---|---|
| TXT | Headings + paragraphs, page separators |
| MD | Docling-style: `#` headings, GitHub tables |
| DOCX | python-docx: Title, Heading 1, List Bullet, Light Grid tables |
| XLSX | openpyxl: README, Text, Table_N…, Metadata, Raw_Words |
| PDF | PyMuPDF overlay invisible text (`render_mode=3`) — OCRmyPDF-style searchable PDF |
| JSON | Full `DocumentResult` dump |
| CSV | All tables concatenated |

## API

See Swagger at `/api/docs`. Key endpoints: `POST /api/ocr` (multipart), `GET /api/jobs/{id}`, `GET /api/jobs/{id}/download/{fmt}`, `GET /api/jobs/{id}/pages/{n}`, `GET /api/sample`, `GET /api/engines`.

## Extending

- **New engine:** add a class in `ocr_engine.py` with `available()` + `recognize(image, lang) -> (words, text, conf)`, register in `engine_status()` + `pick_engine()`.
- **New exporter:** add a function in `exporter.py`, register in `EXPORTERS`, add to frontend `EXPORTS`.
- **Scale jobs:** replace `job_store` threads with Celery + Redis; storage already filesystem-based.

## Docker

Multi-stage build: Node builds React → Python slim + tesseract/poppler/ghostscript → optional PaddleOCR (`INSTALL_PADDLE=false` for lite image). FastAPI serves `frontend/dist` as static files.
