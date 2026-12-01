"""OCR engines: Native (PyMuPDF), Tesseract, PaddleOCR, RapidOCR (ONNX fallback).

Each engine exposes:
  - available() -> bool
  - info() -> dict
  - recognize(image, lang) -> (words, text, avg_conf)

Engines degrade gracefully: if a binary/model is missing, `available()` is
False and the orchestrator picks the next best engine. This keeps the app
usable in minimal environments while using the full stack in Docker.
"""
from __future__ import annotations

import io
import logging
import shutil
from typing import Optional

from PIL import Image

from ..config import TESSERACT_CMD, TESS_TO_PADDLE
from ..models import Word

logger = logging.getLogger(__name__)


# ── Native text layer (PyMuPDF) ────────────────────────────────────────────
def native_words_from_page(page) -> tuple[list[Word], str]:
    """Extract words from a PyMuPDF page's embedded text layer."""
    words: list[Word] = []
    try:
        raw = page.get_text("words")  # x0,y0,x1,y1,word,block,line,word_no
        for item in raw:
            x0, y0, x1, y1, text = item[0], item[1], item[2], item[3], item[4]
            if text.strip():
                words.append(Word(text=text, conf=100.0, x0=x0, y0=y0, x1=x1, y1=y1))
        text = page.get_text("text") or ""
    except Exception as e:
        logger.warning("Native extraction failed: %s", e)
        text = ""
    return words, text


# ── Tesseract ──────────────────────────────────────────────────────────────
class TesseractEngine:
    name = "tesseract"
    display = "Tesseract OCR"

    @staticmethod
    def available() -> bool:
        if TESSERACT_CMD:
            return True
        return shutil.which("tesseract") is not None

    @staticmethod
    def version() -> str:
        try:
            import pytesseract

            if TESSERACT_CMD:
                pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD
            out = pytesseract.get_tesseract_version()
            return str(out)
        except Exception:
            return ""

    @staticmethod
    def languages() -> list[str]:
        try:
            import pytesseract

            if TESSERACT_CMD:
                pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD
            return pytesseract.get_languages() or ["eng"]
        except Exception:
            return ["eng"]

    @staticmethod
    def recognize(image: Image.Image, lang: str = "eng") -> tuple[list[Word], str, float]:
        import pytesseract

        if TESSERACT_CMD:
            pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD
        if lang == "auto":
            raise ValueError("Automatic language detection is not supported; select a language")
        tess_lang = lang
        if tess_lang not in TesseractEngine.languages():
            raise ValueError(f"Tesseract language pack {tess_lang} is not installed")
        config = f"--oem 3 --psm 6 -l {tess_lang}"
        data = pytesseract.image_to_data(image, config=config, output_type=pytesseract.Output.DICT)
        words: list[Word] = []
        confs: list[float] = []
        for i, raw_text in enumerate(data["text"]):
            text = str(raw_text).strip()
            try:
                conf = float(data["conf"][i])
            except (TypeError, ValueError):
                continue
            if not text or conf < 0:
                continue
            x, y = float(data["left"][i]), float(data["top"][i])
            words.append(Word(text=text, conf=min(conf, 100), x0=x, y0=y,
                              x1=x + float(data["width"][i]), y1=y + float(data["height"][i])))
            confs.append(conf)
        return words, " ".join(w.text for w in words), sum(confs) / len(confs) if confs else 0.0



# ── PaddleOCR ──────────────────────────────────────────────────────────────
_paddle_reader = None
_paddle_lock_lang: Optional[str] = None


def _get_paddle_reader(lang: str):
    global _paddle_reader, _paddle_lock_lang
    paddle_lang = TESS_TO_PADDLE.get(lang)
    if not paddle_lang:
        raise ValueError(f"PaddleOCR does not support the selected language: {lang}. Choose Tesseract with the appropriate language pack.")
    if _paddle_reader is None or _paddle_lock_lang != paddle_lang:
        from paddleocr import PaddleOCR  # heavy import — only when needed

        # PaddleOCR 2.x API; 3.x uses PaddleOCR(...) similarly with use_angle_cls
        try:
            _paddle_reader = PaddleOCR(use_angle_cls=True, use_gpu=False, lang=paddle_lang, show_log=False)
        except SystemExit as exc:
            raise RuntimeError("PaddleOCR model initialization failed; check network access and model files") from exc
        _paddle_lock_lang = paddle_lang
    return _paddle_reader


class PaddleEngine:
    name = "paddle"
    display = "PaddleOCR (PP-OCRv4)"

    @staticmethod
    def available() -> bool:
        try:
            import paddleocr  # noqa: F401
            import paddle  # noqa: F401

            return True
        except Exception:
            return False

    @staticmethod
    def version() -> str:
        try:
            import paddleocr

            return getattr(paddleocr, "__version__", "") or "2.x"
        except Exception:
            return ""

    @staticmethod
    def recognize(image: Image.Image, lang: str = "eng") -> tuple[list[Word], str, float]:
        import numpy as np

        reader = _get_paddle_reader(lang)
        arr = np.array(image.convert("RGB"))[:, :, ::-1].copy()  # PaddleOCR expects BGR
        result = reader.ocr(arr, cls=True)
        words: list[Word] = []
        texts: list[str] = []
        confs: list[float] = []
        # result: list per page → list of [bbox, (text, conf)]
        pages = result if isinstance(result, list) else [result]
        for page_res in pages:
            if not page_res:
                continue
            for item in page_res:
                try:
                    bbox, (text, conf) = item[0], item[1]
                    xs = [p[0] for p in bbox]
                    ys = [p[1] for p in bbox]
                    words.append(
                        Word(
                            text=text,
                            conf=float(conf) * 100.0,
                            x0=float(min(xs)),
                            y0=float(min(ys)),
                            x1=float(max(xs)),
                            y1=float(max(ys)),
                        )
                    )
                    texts.append(text)
                    confs.append(float(conf) * 100.0)
                except Exception:
                    continue
        avg = sum(confs) / len(confs) if confs else 0.0
        return words, " ".join(texts), avg


# ── RapidOCR (ONNX) — lightweight fallback, no tesseract binary needed ─────
_rapid_engine = None


class RapidEngine:
    name = "rapid"
    display = "RapidOCR (ONNX fallback)"

    @staticmethod
    def available() -> bool:
        try:
            from rapidocr_onnxruntime import RapidOCR  # noqa: F401

            return True
        except Exception:
            return False

    @staticmethod
    def recognize(image: Image.Image, lang: str = "eng") -> tuple[list[Word], str, float]:
        global _rapid_engine
        if lang not in {"eng", "chi_sim"}:
            raise ValueError("RapidOCR fallback supports English and Simplified Chinese only")
        from rapidocr_onnxruntime import RapidOCR

        if _rapid_engine is None:
            _rapid_engine = RapidOCR()
        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="PNG")
        result, _elapse = _rapid_engine(buf.getvalue())
        words: list[Word] = []
        texts: list[str] = []
        confs: list[float] = []
        if result:
            for item in result:
                try:
                    bbox, text, conf = item[0], item[1], float(item[2])
                    xs = [p[0] for p in bbox]
                    ys = [p[1] for p in bbox]
                    words.append(
                        Word(
                            text=text,
                            conf=conf * 100.0,
                            x0=float(min(xs)),
                            y0=float(min(ys)),
                            x1=float(max(xs)),
                            y1=float(max(ys)),
                        )
                    )
                    texts.append(text)
                    confs.append(conf * 100.0)
                except Exception:
                    continue
        avg = sum(confs) / len(confs) if confs else 0.0
        return words, " ".join(texts), avg


def engine_status() -> list[dict]:
    """Return availability info for all engines (for /api/engines)."""
    out = []
    # Tesseract
    try:
        tess_avail = TesseractEngine.available()
        tess_ver = TesseractEngine.version() if tess_avail else ""
        tess_langs = TesseractEngine.languages() if tess_avail else []
    except Exception:
        tess_avail, tess_ver, tess_langs = False, "", []
    out.append(
        {
            "id": "tesseract",
            "name": "Tesseract OCR",
            "description": "Fast, reliable OCR for clean printed text. 100+ languages. OCRmyPDF's engine.",
            "available": tess_avail,
            "version": tess_ver,
            "languages": tess_langs[:20],
            "best_for": "Clean scans, invoices, forms",
        }
    )
    # Paddle
    try:
        paddle_avail = PaddleEngine.available()
        paddle_ver = PaddleEngine.version() if paddle_avail else ""
    except Exception:
        paddle_avail, paddle_ver = False, ""
    out.append(
        {
            "id": "paddle",
            "name": "PaddleOCR (PP-OCRv4)",
            "description": "Deep-learning text detection and recognition with multilingual models.",
            "available": paddle_avail,
            "version": paddle_ver,
            "languages": ["en", "hi", "ar", "ch", "fr", "de", "es", "ru", "ja", "ko", "…"],
            "best_for": "Printed text and multilingual scans",
        }
    )
    # Rapid
    try:
        rapid_avail = RapidEngine.available()
    except Exception:
        rapid_avail = False
    out.append(
        {
            "id": "rapid",
            "name": "RapidOCR (ONNX)",
            "description": "Lightweight ONNX OCR fallback — works without Tesseract binary. English + Chinese.",
            "available": rapid_avail,
            "version": "",
            "languages": ["en", "ch"],
            "best_for": "Fallback when Tesseract/Paddle unavailable",
        }
    )
    # Native
    out.append(
        {
            "id": "native",
            "name": "Native Text Layer",
            "description": "Extracts embedded text from digital PDFs instantly (no OCR needed).",
            "available": True,
            "version": "",
            "languages": ["all"],
            "best_for": "Digital PDFs with text layer",
        }
    )
    return out


def pick_engine(requested: str, native_chars: int) -> tuple[str, list[str]]:
    """Decide which OCR engine to use. Returns (engine_id, warnings)."""
    warnings: list[str] = []
    req = (requested or "auto").lower()
    if req == "rapid":
        if RapidEngine.available():
            return "rapid", warnings
        raise RuntimeError("RapidOCR is not installed")
    if req == "native":
        return "native", warnings
    if req == "tesseract":
        if TesseractEngine.available():
            return "tesseract", warnings
        warnings.append("Tesseract binary not found — falling back to RapidOCR/Native.")
        if RapidEngine.available():
            return "rapid", warnings
        return "native", warnings
    if req == "paddle":
        if PaddleEngine.available():
            return "paddle", warnings
        warnings.append("PaddleOCR not installed — falling back to Tesseract/RapidOCR/Native.")
        if TesseractEngine.available():
            return "tesseract", warnings
        if RapidEngine.available():
            return "rapid", warnings
        return "native", warnings
    if req == "both":
        # Handled by orchestrator (runs two engines)
        return "both", warnings
    # auto
    if native_chars >= 120:
        return "native", warnings
    if PaddleEngine.available():
        return "paddle", warnings
    if TesseractEngine.available():
        return "tesseract", warnings
    if RapidEngine.available():
        return "rapid", warnings
    warnings.append("No OCR engine available — using native text layer only.")
    return "native", warnings


def run_engine(engine_id: str, image: Image.Image, lang: str) -> tuple[list[Word], str, float]:
    if engine_id == "tesseract":
        return TesseractEngine.recognize(image, lang)
    if engine_id == "paddle":
        return PaddleEngine.recognize(image, lang)
    if engine_id == "rapid":
        return RapidEngine.recognize(image, lang)
    return [], "", 0.0
