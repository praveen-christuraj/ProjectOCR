# DocuMind OCR Studio — Intelligent PDF OCR & Structured Extraction

> Turn any PDF — scanned, digital, or mixed — into clean, structured data.
> Extract **text, tables, headings and layout** with **PaddleOCR + Tesseract**,
> then export to **TXT, DOCX, XLSX, PDF, JSON, Markdown & CSV** from a beautiful web UI.

![Docker](https://img.shields.io/badge/docker-ready-2496ed?style=flat-square)
![Engines](https://img.shields.io/badge/engines-PaddleOCR%20%7C%20Tesseract-7c3aed?style=flat-square)
![Exports](https://img.shields.io/badge/exports-TXT%20DOCX%20XLSX%20PDF%20JSON-0ea5e9?style=flat-square)

---

## ✨ Why DocuMind?

| Problem | DocuMind solution |
|---|---|
| Scanned PDFs are just images | Render → preprocess (deskew/denoise/binarize) → OCR with confidence |
| Tables lost in plain text | Dedicated table extraction (lines + OCR word-grid + heuristic OCR word-grid) → Excel sheets |
| One OCR engine fails on some docs | **Auto** picks best engine; **Compare** runs Paddle + Tesseract side-by-side |
| Exports are messy | Styled DOCX, multi-sheet XLSX, searchable PDF, clean TXT/MD/JSON |
| Ugly dev tools | Light / Dark themes, drag-&-drop, live preview, history, stats |

**Inspired by the best open-source document AI:**
- [Docling](https://github.com/docling-project/docling) — structured conversion (MD/JSON/DOCX), layout & reading order
- [OCRmyPDF](https://github.com/ocrmypdf/OCRmyPDF) — searchable PDF, deskew, preprocessing, language packs
- [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) — PP-OCR text detection and recognition
- [img2table](https://github.com/xavctn/img2table) — image/PDF → DataFrame/Excel table extraction
- [Smart-OCR-Table-Extractor](https://github.com/DevBySimmi/Smart-OCR-Table-Extractor) — header detection, structured table output
- [MinerU (Magic-PDF)](https://github.com/opendatalab/MinerU) — layout parsing, formula/reading-order awareness

DocuMind brings their ideas together in one local-first app you run with Docker.

---

## 🚀 Quick Start (Docker — recommended)

**Prerequisites:** Docker Desktop / Docker Engine installed.

```bash
git clone https://github.com/praveen-christuraj/ProjectOCR.git
cd ProjectOCR
cp .env.example .env   # optional — defaults work out of the box
docker compose up --build
```

Open **http://localhost:8000** 🎉

- Single container serves API + React UI
- Uploads & results persist in `./data` (bind-mounted)
- Stop with `docker compose down`

### Docker options

```bash
# Run on a different port
PORT=8080 docker compose up --build   # then open http://localhost:8080

# Rebuild after code changes
docker compose up --build --force-recreate

# View logs
docker compose logs -f documind

# Lightweight image without PaddleOCR (Tesseract + RapidOCR only, ~1.2 GB smaller)
docker build --build-arg INSTALL_PADDLE=false -t documind:lite .
docker run -p 8000:8000 documind:lite
```

> **First run note:** PaddleOCR downloads models (~200 MB) on first use and caches them in `./data/.paddleocr` (internet access is required for the first run). Tesseract works offline immediately. If you have no GPU, everything runs on CPU — just slower on large PDFs.

---

## 🖥️ Local Development (without Docker)

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# optional: pip install -r requirements-optional.txt   # PaddleOCR, Docling, etc.
uvicorn app.main:app --reload --port 8000

# Frontend (new terminal)
cd frontend
npm install
npm run dev        # http://localhost:5173  (proxies /api → :8000)
```

**System deps for Tesseract (Linux/macOS):**
```bash
# Ubuntu/Debian
sudo apt install tesseract-ocr
# macOS
brew install tesseract
# Windows: install Tesseract-OCR and add to PATH
```
The Docker image installs these for you.

---

## 🎛️ How to Use

1. **Drop a PDF** (or click to browse). Images (PNG/JPG) work too — they're treated as 1-page documents.
2. **Pick an engine:**
   - **Auto (recommended)** — uses native text layer if present, otherwise best available OCR engine
   - **PaddleOCR** — text recognition for supported languages; table structure is estimated separately
   - **Tesseract** — works well on clean printed text (English pack included by default)
   - **Compare Both** — runs Paddle + Tesseract, selects the higher-confidence page result and shows both scores
3. **Tune options:** language, DPI (200/300/400), preprocessing (deskew, denoise, binarize), and table extraction.
4. **Click Extract** → watch progress → explore **Text / Tables / Preview / JSON** tabs.
5. **Export** with one click: TXT, DOCX, XLSX, PDF, JSON, MD, CSV. Tables in XLSX get their own sheet each.

Try the built-in **Sample PDF** button if you don't have a test file handy.

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────┐
│  React UI (Vite) — light/dark, drag-drop, result viewer │
│  http://localhost:8000  (served by FastAPI in prod)     │
└──────────────────────────┬──────────────────────────────┘
                           │ REST /api
┌──────────────────────────▼──────────────────────────────┐
│  FastAPI backend                                        │
│  ┌────────────┐  ┌──────────────┐  ┌────────────────┐  │
│  │ PDF render │→ │ Preprocess   │→ │ OCR engines    │  │
│  │ (PyMuPDF)  │  │ deskew/denoise│  │ Paddle/Tess/   │  │
│  └────────────┘  └──────────────┘  │ Rapid/Native   │  │
│                                  └───────┬────────┘  │
│  ┌────────────┐  ┌──────────────┐  ┌─────▼────────┐  │
│  │ Layout     │← │ Table extract│← │ Word grid +  │  │
│  │ headings/  │  │ pdfplumber + │  │ confidence   │  │
│  │ lists      │  │ OCR grouping │  └──────────────┘  │
│  └─────┬──────┘  └──────┬───────┘                     │
│        └────────┬───────┘                             │
│  ┌──────▼─────────────────────────────────────────┐   │
│  │ Exporters: TXT · DOCX · XLSX · PDF · JSON · MD │   │
│  └────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────┘
        data/jobs/<id>/  ← uploads, result.json, exports
```

**Pipeline per page:**
1. Render at chosen DPI with PyMuPDF
2. Preprocess (OpenCV): grayscale → deskew → denoise → adaptive threshold (toggleable)
3. OCR → words with bounding boxes + confidence
4. Group words → lines → blocks (heading / paragraph / list) in reading order
5. Extract tables (vector lines first, then OCR word-grid fallback)
6. Assemble document → exporters

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/ENGINES.md](docs/ENGINES.md).

---

## 📦 Exports — what's inside each file

| Format | Contents |
|---|---|
| **TXT** | Clean plain text, page separators, headings preserved |
| **DOCX** | Styled Word doc: title, headings, paragraphs, formatted tables, metadata footer |
| **XLSX** | Multi-sheet workbook: `README`, `Text`, `Table_1…N`, `Metadata`, `Raw_Words` (with confidence) |
| **PDF** | Searchable PDF (original pages + invisible OCR text layer, OCRmyPDF-style) |
| **JSON** | Full structured document: pages, blocks, words, tables, stats |
| **MD** | Markdown with headings + GitHub-style tables (Docling-style) |
| **CSV** | First extracted table (or all tables concatenated with separators) |

---

## ⚙️ Configuration (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `8000` | Host port for Docker |
| `DATA_DIR` | `./data` | Where jobs/uploads are stored |
| `MAX_UPLOAD_MB` | `50` | Max PDF size |
| `DEFAULT_ENGINE` | `auto` | `auto` / `paddle` / `tesseract` / `both` |
| `DEFAULT_DPI` | `300` | OCR render resolution |
| `INSTALL_PADDLE` | `true` | Docker build arg — include PaddleOCR |

---

## 🔌 API

Interactive docs at **http://localhost:8000/api/docs** (Swagger).

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Health + engine availability |
| `GET` | `/api/engines` | Engine status, languages, versions |
| `POST` | `/api/ocr` | Upload PDF + options → job |
| `GET` | `/api/jobs` | List jobs |
| `GET` | `/api/jobs/{id}` | Job status + result |
| `GET` | `/api/jobs/{id}/download/{format}` | Download export (`txt,docx,xlsx,pdf,json,md,csv`) |
| `GET` | `/api/jobs/{id}/pages/{n}` | Page preview image (PNG) |
| `GET` | `/api/sample` | Generate + extract a sample PDF |
| `DELETE` | `/api/jobs/{id}` | Delete job |

---

## 🛡️ Privacy & Limits

This is a local, single-user tool without authentication. Docker Compose binds to `127.0.0.1` by default; do not expose it to a public network without adding authentication and appropriate security controls. Results and source documents remain in `./data` until deleted. Jobs run sequentially; an interrupted in-progress job must be submitted again.

Table and reading-order detection use heuristics, not Docling, MinerU or PP-Structure models. Scanned, complex or borderless tables may need correction. OCR confidence values from different engines are not directly comparable; native-text confidence is a placeholder. Searchable PDF overlays use standard PDF fonts and may not preserve all non-Latin scripts. Verify important output against the original.

- **Local processing.** Documents are processed locally. PaddleOCR downloads model files from the internet on first use; no cloud OCR API is used.
- Max upload 50 MB (configurable). Jobs stored under `data/` — delete anytime from the UI.
- OCR quality depends on scan quality: 300 DPI + preprocessing helps most documents.

---

## 🤝 Contributing

Issues & PRs welcome. See `docs/ARCHITECTURE.md` for where to add a new engine or exporter.

## 📄 License

No license has been specified for this repository.

---

*Built with FastAPI, React, PaddleOCR, Tesseract, PyMuPDF, pdfplumber, python-docx & openpyxl.*
