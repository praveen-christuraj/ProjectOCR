"""PDF processing orchestrator — render → preprocess → OCR → layout → tables.

This is the heart of DocuMind. It ties together PyMuPDF rendering,
OCRmyPDF-style preprocessing, Paddle/Tesseract OCR, Docling-style layout
analysis and img2table-style table extraction.
"""
from __future__ import annotations

import io
import logging
import time
from pathlib import Path

from PIL import Image

from ..models import DocumentResult, PageResult, Stats
from . import job_store
from .layout import build_blocks
from .ocr_engine import native_words_from_page, pick_engine, run_engine
from .preprocessor import preprocess_image
from .table_extractor import extract_all_tables

logger = logging.getLogger(__name__)


def _render_page_image(page, dpi: int) -> Image.Image:
    import fitz

    zoom = dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    return img


def _is_image_file(path: Path) -> bool:
    return path.suffix.lower() in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


def process_document(
    job_id: str,
    file_path: Path,
    filename: str,
    engine_requested: str = "auto",
    language: str = "eng",
    dpi: int = 300,
    deskew: bool = True,
    denoise: bool = True,
    binarize: bool = False,
    extract_tables: bool = True,
    max_pages: int = 50,
) -> DocumentResult:
    import fitz

    start = time.time()
    warnings: list[str] = []
    pages: list[PageResult] = []
    pages_words: dict[int, list] = {}
    metadata: dict = {}

    # ── Open document ──────────────────────────────────────────────────────
    is_image = _is_image_file(file_path)
    if is_image:
        doc = None
        page_count = 1
        metadata = {"format": "image", "filename": filename}
    else:
        doc = fitz.open(str(file_path))
        page_count = min(len(doc), max_pages)
        metadata = {
            "title": doc.metadata.get("title", ""),
            "author": doc.metadata.get("author", ""),
            "subject": doc.metadata.get("subject", ""),
            "creator": doc.metadata.get("creator", ""),
            "producer": doc.metadata.get("producer", ""),
            "page_count": len(doc),
            "format": "pdf",
            "filename": filename,
        }
        if len(doc) > max_pages:
            warnings.append(f"Document has {len(doc)} pages — processing first {max_pages}.")

    # ── Per-page processing ────────────────────────────────────────────────
    for pno in range(1, page_count + 1):
        job_store.update_job(job_id, progress=int((pno - 1) / max(page_count, 1) * 85), message=f"Processing page {pno}/{page_count}…")
        if is_image:
            image = Image.open(file_path).convert("RGB")
            native_words, native_text = [], ""
            page_height = image.size[1]
        else:
            page = doc[pno - 1]
            native_words, native_text = native_words_from_page(page)
            page_height = page.rect.height
            image = _render_page_image(page, dpi)

        native_chars = len(native_text.strip())
        engine_id, eng_warnings = pick_engine(engine_requested, native_chars)
        warnings.extend([w for w in eng_warnings if w not in warnings])

        # Preprocess for OCR (skip for native-only)
        ocr_image = image
        _info = {}
        if engine_id != "native":
            ocr_image, _info = preprocess_image(image, deskew=deskew, denoise=denoise, binarize=binarize)

        words, ocr_text, avg_conf = [], "", 0.0
        used_engine = engine_id

        if engine_id == "native":
            words = native_words
            ocr_text = native_text
            avg_conf = 100.0 if native_words else 0.0
        elif engine_id == "both":
            # Run Tesseract + Paddle (or Rapid) and merge — prefer higher-confidence words
            from .ocr_engine import PaddleEngine, RapidEngine, TesseractEngine

            results = []
            if TesseractEngine.available():
                try:
                    results.append(("tesseract",) + TesseractEngine.recognize(ocr_image, language))
                except Exception as e:
                    warnings.append(f"Tesseract failed on page {pno}: {e}")
            if PaddleEngine.available():
                try:
                    results.append(("paddle",) + PaddleEngine.recognize(ocr_image, language))
                except Exception as e:
                    warnings.append(f"PaddleOCR failed on page {pno}: {e}")
            if not results and RapidEngine.available():
                try:
                    results.append(("rapid",) + RapidEngine.recognize(ocr_image, language))
                except Exception as e:
                    warnings.append(f"RapidOCR failed on page {pno}: {e}")
            if results:
                # Merge: use words from best-confidence engine, note the other
                results.sort(key=lambda r: r[3], reverse=True)
                best_name, words, ocr_text, avg_conf = results[0]
                used_engine = f"both(best={best_name})"
                if len(results) > 1:
                    warnings.append(
                        f"Page {pno}: compare mode — {results[0][0]} conf {results[0][3]:.0f}% vs "
                        + ", ".join(f"{r[0]} {r[3]:.0f}%" for r in results[1:])
                    )
            else:
                if not native_words:
                    raise RuntimeError(f"No OCR engine could process page {pno}. Check the engine installation and language pack.")
                warnings.append(f"Page {pno}: OCR engines failed; using the native text layer.")
                words, ocr_text = native_words, native_text
                used_engine = "native(fallback)"
        else:
            try:
                words, ocr_text, avg_conf = run_engine(engine_id, ocr_image, language)
                if not words and native_words:
                    # OCR returned nothing — fall back to native text
                    words, ocr_text, used_engine = native_words, native_text, "native(fallback)"
            except Exception as e:
                warnings.append(f"{engine_id} failed on page {pno}: {e}")
                from .ocr_engine import TesseractEngine, RapidEngine
                for name, cls in (("tesseract", TesseractEngine), ("rapid", RapidEngine)):
                    if name != engine_id and cls.available():
                        try:
                            words, ocr_text, avg_conf = cls.recognize(ocr_image, language)
                            used_engine = name
                            warnings.append(f"Page {pno}: used {name} as a fallback.")
                            break
                        except Exception as fallback_error:
                            warnings.append(f"{name} failed on page {pno}: {fallback_error}")
                else:
                    if not native_words:
                        raise RuntimeError(f"OCR failed on page {pno}; no usable fallback. {e}") from e
                    words, ocr_text, used_engine = native_words, native_text, "native(fallback)"

        # Scale OCR pixel coords → PDF points for searchable-PDF overlay consistency
        # (layout grouping works in either space; keep as-is for OCR, native already points)
        blocks, plain_text = build_blocks(words, pno, page_height=page_height if used_engine == "native" else ocr_image.size[1])
        if not plain_text.strip() and ocr_text.strip():
            plain_text = ocr_text.strip()
        if not plain_text.strip() and native_text.strip():
            plain_text = native_text.strip()
        if not plain_text.strip():
            warnings.append(f"No text detected on page {pno}; it may be blank or OCR may have missed content.")

        pages_words[pno] = words
        pages.append(
            PageResult(
                page_number=pno,
                text=plain_text,
                blocks=blocks,
                words=words,
                native_text=native_text,
                native_chars=native_chars,
                ocr_chars=len(ocr_text),
                engine=used_engine,
                avg_confidence=avg_conf,
                deskew_angle=_info.get("deskew_angle", 0.0) if not used_engine.startswith("native") else 0.0,
                image_width=image.width, image_height=image.height,
            )
        )

    if doc is not None:
        doc.close()

    # ── Tables ─────────────────────────────────────────────────────────────
    job_store.update_job(job_id, progress=90, message="Extracting tables…")
    tables = []
    if extract_tables:
        pdf_path = str(file_path) if not is_image else None
        try:
            tables = [t for t in extract_all_tables(pdf_path, pages_words) if t.page <= page_count]
        except Exception as e:
            warnings.append(f"Table extraction failed: {e}")
    # Attach tables to pages
    for t in tables:
        for pg in pages:
            if pg.page_number == t.page:
                pg.tables.append(t)

    # ── Assemble ───────────────────────────────────────────────────────────
    full_text = "\n\n".join(f"--- Page {p.page_number} ---\n{p.text}" for p in pages)
    word_count = sum(len(p.words) for p in pages)
    confs = [p.avg_confidence for p in pages if p.avg_confidence > 0]
    avg_conf = sum(confs) / len(confs) if confs else 0.0
    native_ratio = (
        sum(p.native_chars for p in pages) / max(1, sum(len(p.text) for p in pages))
    )
    engines_used = sorted({p.engine for p in pages})
    elapsed = time.time() - start

    result = DocumentResult(
        id=job_id,
        filename=filename,
        engine_requested=engine_requested,
        engine_used=", ".join(engines_used),
        language=language,
        dpi=dpi,
        pages=pages,
        tables=tables,
        full_text=full_text,
        stats=Stats(
            page_count=len(pages),
            word_count=word_count,
            table_count=len(tables),
            avg_confidence=round(avg_conf, 1),
            native_text_ratio=round(min(native_ratio, 1.0), 3),
            processing_time_sec=round(elapsed, 2),
        ),
        metadata=metadata,
        warnings=warnings,
    )
    job_store.save_result(job_id, result)
    return result
