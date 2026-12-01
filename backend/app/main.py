"""DocuMind OCR Studio — FastAPI application.

Serves the React frontend (static build) + REST API for OCR jobs.
Run: uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import io
import logging
from urllib.parse import quote
import threading
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .config import (
    DATA_DIR,
    DEFAULT_ENGINE,
    DEFAULT_DPI,
    FRONTEND_DIST,
    JOBS_DIR,
    MAX_UPLOAD_MB,
    SUPPORTED_LANGUAGES,
    UPLOADS_DIR,
)
from .models import HealthResponse
from .services import job_store
from .services.exporter import export
from .services.ocr_engine import engine_status
from .services.pdf_processor import process_document

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

DATA_DIR.mkdir(parents=True, exist_ok=True)
JOBS_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(
    title="DocuMind OCR Studio",
    description="Intelligent PDF OCR & structured extraction — PaddleOCR + Tesseract → TXT/DOCX/XLSX/PDF/JSON",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)


OCR_LOCK = threading.Lock()  # Paddle readers are shared and not thread-safe.

ALLOWED_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


# ── API ────────────────────────────────────────────────────────────────────
@app.get("/api/health", response_model=HealthResponse, tags=["system"])
def health():
    engines = {e["id"]: e["available"] for e in engine_status()}
    return HealthResponse(engines=engines, data_dir=str(DATA_DIR))


@app.get("/api/engines", tags=["system"])
def engines():
    return {"engines": engine_status(), "languages": SUPPORTED_LANGUAGES}


@app.get("/api/languages", tags=["system"])
def languages():
    return SUPPORTED_LANGUAGES


@app.post("/api/ocr", tags=["jobs"])
async def create_ocr_job(
    file: UploadFile = File(...),
    engine: str = Form(DEFAULT_ENGINE),
    language: str = Form("eng"),
    dpi: int = Form(DEFAULT_DPI),
    deskew: bool = Form(True),
    denoise: bool = Form(True),
    binarize: bool = Form(False),
    extract_tables: bool = Form(True),
    max_pages: int = Form(50),
):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(400, f"Unsupported file type '{ext}'. Upload a PDF or image.")
    if engine not in {"auto", "paddle", "tesseract", "both", "native", "rapid"}:
        raise HTTPException(400, "Invalid OCR engine")
    if language not in SUPPORTED_LANGUAGES:
        raise HTTPException(400, "Unsupported language")
    if not 100 <= dpi <= 400 or not 1 <= max_pages <= 200:
        raise HTTPException(400, "DPI must be 100–400 and max_pages must be 1–200")
    content = await file.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File too large. Max {MAX_UPLOAD_MB} MB.")
    if len(content) == 0:
        raise HTTPException(400, "Empty file.")

    job = job_store.create_job(file.filename or "document.pdf")
    upload_path = job_store.job_file(job.id, "source" + ext)
    upload_path.write_bytes(content)

    def _work():
        try:
            job_store.update_job(job.id, status="processing", progress=5, message="Starting…")
            result = process_document(
                job_id=job.id,
                file_path=upload_path,
                filename=file.filename or "document.pdf",
                engine_requested=engine,
                language=language,
                dpi=dpi,
                deskew=deskew,
                denoise=denoise,
                binarize=binarize,
                extract_tables=extract_tables,
                max_pages=max_pages,
            )
            job_store.update_job(job.id, status="done", progress=100, message="Done", result=result)
        except Exception as e:
            logger.exception("Job %s failed", job.id)
            job_store.update_job(job.id, status="error", progress=0, message="Failed", error=str(e))

    def _run():
        with OCR_LOCK:
            _work()

    threading.Thread(target=_run, daemon=True).start()
    return {"job_id": job.id, "status": "processing", "filename": file.filename}


@app.get("/api/jobs", tags=["jobs"])
def list_jobs():
    jobs = job_store.list_jobs()
    return [
        {
            "id": j.id,
            "status": j.status,
            "progress": j.progress,
            "message": j.message,
            "filename": j.filename,
            "created_at": j.created_at.isoformat(),
            "error": j.error,
            "stats": j.result.stats.model_dump() if j.result else None,
        }
        for j in jobs
    ]


@app.get("/api/jobs/{job_id}", tags=["jobs"])
def get_job(job_id: str):
    job = job_store.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@app.get("/api/jobs/{job_id}/download/{fmt}", tags=["jobs"])
def download(job_id: str, fmt: str):
    job = job_store.get_job(job_id)
    if not job or not job.result:
        raise HTTPException(404, "Result not ready or job not found")
    fmt = fmt.lower()
    if fmt not in {"txt", "docx", "xlsx", "pdf", "json", "md", "csv"}:
        raise HTTPException(400, f"Unsupported format '{fmt}'")
    # Find source file for searchable PDF
    source_path = None
    job_dir = JOBS_DIR / job_id
    for p in job_dir.glob("source.*"):
        source_path = str(p)
        break
    try:
        data, mime, ext = export(job.result, fmt, source_path)
    except Exception as e:
        raise HTTPException(500, f"Export failed: {e}")
    stem = Path(job.result.filename).stem or "document"
    filename = f"{stem}_documind{ext}"
    return Response(content=data, media_type=mime, headers={"Content-Disposition": f"attachment; filename=documind{ext}; filename*=UTF-8''{quote(filename)}"})


@app.get("/api/jobs/{job_id}/pages/{page_number}", tags=["jobs"])
def page_preview(job_id: str, page_number: int, dpi: int = 150):
    """Render a page preview PNG (for the UI preview tab)."""
    import fitz

    job = job_store.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if not 72 <= dpi <= 200:
        raise HTTPException(400, "Preview DPI must be 72–200")
    # Locate source
    source = None
    for p in (JOBS_DIR / job_id).glob("source.*"):
        source = p
        break
    if source is None:
        raise HTTPException(404, "Source file not found")
    if source.suffix.lower() in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}:
        if page_number != 1:
            raise HTTPException(404, "Page out of range")
        return FileResponse(source)
    try:
        doc = fitz.open(str(source))
        if page_number < 1 or page_number > len(doc):
            doc.close()
            raise HTTPException(404, "Page out of range")
        page = doc[page_number - 1]
        zoom = dpi / 72.0
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        doc.close()
        return Response(content=pix.tobytes("png"), media_type="image/png")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Preview failed: {e}")


@app.delete("/api/jobs/{job_id}", tags=["jobs"])
def delete_job(job_id: str):
    job = job_store.get_job(job_id)
    if job and job.status in ("queued", "processing"):
        raise HTTPException(409, "Cannot delete a running job")
    ok = job_store.delete_job(job_id)
    if not ok:
        raise HTTPException(404, "Job not found")
    return {"deleted": job_id}


@app.get("/api/sample", tags=["jobs"])
def sample():
    """Generate a sample PDF with text + table and run OCR on it (demo)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    job = job_store.create_job("sample_invoice.pdf")
    sample_path = job_store.job_file(job.id, "source.pdf")
    styles = getSampleStyleSheet()
    doc_tpl = SimpleDocTemplate(str(sample_path), pagesize=A4, topMargin=40, bottomMargin=40)
    story = []
    story.append(Paragraph("Acme Corporation — Quarterly Invoice", styles["Title"]))
    story.append(Spacer(1, 12))
    story.append(Paragraph("Invoice Summary", styles["Heading1"]))
    story.append(
        Paragraph(
            "This invoice summarises products sold during Q3 2026. All amounts are in USD. "
            "Payment is due within 30 days of issue. Please quote the invoice number on your payment.",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 12))
    data = [
        ["Item", "Quantity", "Unit Price", "Total"],
        ["Wireless Keyboard", "12", "$49.99", "$599.88"],
        ["USB-C Hub", "8", "$29.50", "$236.00"],
        ["Monitor Stand", "5", "$39.00", "$195.00"],
        ["Laptop Sleeve", "20", "$15.75", "$315.00"],
        ["Grand Total", "", "", "$1,345.88"],
    ]
    t = Table(data, colWidths=[180, 80, 90, 90])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4F46E5")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#EEF2FF")]),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 12))
    story.append(Paragraph("Notes", styles["Heading1"]))
    story.append(
        Paragraph(
            "• Free shipping on orders over $500\n• 2-year warranty included\n• Support: billing@acme.example",
            styles["Normal"],
        )
    )
    doc_tpl.build(story)


    def _work():
        try:
            job_store.update_job(job.id, status="processing", progress=5, message="Starting sample…")
            result = process_document(
                job_id=job.id,
                file_path=sample_path,
                filename="sample_invoice.pdf",
                engine_requested="auto",
                language="eng",
                dpi=300,
                extract_tables=True,
            )
            job_store.update_job(job.id, status="done", progress=100, message="Done", result=result)
        except Exception as e:
            logger.exception("Sample job failed")
            job_store.update_job(job.id, status="error", error=str(e))

    def _run():
        with OCR_LOCK:
            _work()

    threading.Thread(target=_run, daemon=True).start()
    return {"job_id": job.id, "status": "processing", "filename": "sample_invoice.pdf"}


# ── Frontend static files (production) ─────────────────────────────────────
if FRONTEND_DIST.exists() and (FRONTEND_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
else:
    @app.get("/", tags=["system"])
    def root():
        return JSONResponse(
            {
                "app": "DocuMind OCR Studio",
                "message": "API is running. Frontend not built — run `npm run build` in frontend/ or use Docker.",
                "docs": "/api/docs",
                "health": "/api/health",
            }
        )
