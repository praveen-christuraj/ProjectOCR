"""Application configuration — reads from environment / .env."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
PROJECT_ROOT = BASE_DIR.parent


def _data_dir() -> Path:
    raw = os.getenv("DATA_DIR", str(PROJECT_ROOT / "data"))
    p = Path(raw)
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    return p


DATA_DIR = _data_dir()
JOBS_DIR = DATA_DIR / "jobs"
UPLOADS_DIR = DATA_DIR / "uploads"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
# In Docker the frontend build is copied to /app/frontend/dist
ALT_FRONTEND_DIST = Path("/app/frontend/dist")
if ALT_FRONTEND_DIST.exists():
    FRONTEND_DIST = ALT_FRONTEND_DIST

MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "50"))
DEFAULT_ENGINE = os.getenv("DEFAULT_ENGINE", "auto").lower()
DEFAULT_DPI = int(os.getenv("DEFAULT_DPI", "300"))
DEFAULT_LANGUAGE = os.getenv("DEFAULT_LANGUAGE", "eng")

# Tesseract binary override (useful on Windows)
TESSERACT_CMD = os.getenv("TESSERACT_CMD", "")

SUPPORTED_LANGUAGES = {
    "eng": "English",
    "hin": "Hindi",
    "ara": "Arabic",
    "chi_sim": "Chinese (Simplified)",
    "chi_tra": "Chinese (Traditional)",
    "fra": "French",
    "deu": "German",
    "spa": "Spanish",
    "por": "Portuguese",
    "rus": "Russian",
    "jpn": "Japanese",
    "kor": "Korean",
    "ita": "Italian",
    "nld": "Dutch",
    "tur": "Turkish",
    "vie": "Vietnamese",
    "tha": "Thai",
    "ind": "Indonesian",
    "mal": "Malayalam",
    "tam": "Tamil",
    "tel": "Telugu",
    "kan": "Kannada",
    "guj": "Gujarati",
    "pan": "Punjabi",
    "ben": "Bengali",
    "mar": "Marathi",
    "urd": "Urdu",
    "fas": "Persian",
    "heb": "Hebrew",
    "pol": "Polish",
    "ukr": "Ukrainian",
    "swe": "Swedish",
    "nor": "Norwegian",
    "dan": "Danish",
    "fin": "Finnish",
    "ces": "Czech",
    "ell": "Greek",
    "ron": "Romanian",
    "hun": "Hungarian",
}

# Map Tesseract codes → PaddleOCR lang codes (subset)
TESS_TO_PADDLE = {
    "eng": "en", "hin": "hi", "ara": "ar", "chi_sim": "ch", "chi_tra": "chinese_cht",
    "fra": "fr", "deu": "de", "spa": "es", "por": "pt", "rus": "ru",
    "jpn": "japan", "kor": "korean", "ita": "it", "nld": "nl", "tur": "tr",
    "vie": "vi", "ind": "id", "tam": "ta", "tel": "te", "kan": "ka",
    "mar": "mr", "urd": "ur", "fas": "fa", "pol": "pl", "ukr": "uk",
    "swe": "sv", "nor": "no", "dan": "da", "ces": "cs", "ron": "ro", "hun": "hu",
}
