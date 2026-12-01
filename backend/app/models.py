"""Pydantic models for OCR jobs and structured results."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Word(BaseModel):
    text: str
    conf: float = Field(default=0.0, ge=0.0, le=100.0)
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 0.0
    y1: float = 0.0


class Block(BaseModel):
    type: Literal["heading", "paragraph", "list", "caption", "table_caption", "unknown"] = "paragraph"
    text: str
    conf: float = 0.0
    page: int = 1


class Table(BaseModel):
    id: str
    page: int
    rows: list[list[str]]
    headers: list[str] = []
    confidence: float = 0.0
    method: str = "ocr-grid"
    bbox: Optional[list[float]] = None


class PageResult(BaseModel):
    page_number: int
    text: str
    blocks: list[Block] = []
    words: list[Word] = []
    tables: list[Table] = []
    native_text: str = ""
    native_chars: int = 0
    ocr_chars: int = 0
    engine: str = "native"
    avg_confidence: float = 0.0
    deskew_angle: float = 0.0
    image_width: int = 0
    image_height: int = 0


class Stats(BaseModel):
    page_count: int = 0
    word_count: int = 0
    table_count: int = 0
    avg_confidence: float = 0.0
    native_text_ratio: float = 0.0
    processing_time_sec: float = 0.0


class DocumentResult(BaseModel):
    id: str
    filename: str
    engine_requested: str = "auto"
    engine_used: str = "auto"
    language: str = "eng"
    dpi: int = 300
    created_at: datetime = Field(default_factory=utcnow)
    pages: list[PageResult] = []
    tables: list[Table] = []
    full_text: str = ""
    stats: Stats = Stats()
    metadata: dict[str, Any] = {}
    warnings: list[str] = []


class JobStatus(BaseModel):
    id: str
    status: Literal["queued", "processing", "done", "error"] = "queued"
    progress: int = 0
    message: str = ""
    filename: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    result: Optional[DocumentResult] = None
    error: Optional[str] = None


class EngineInfo(BaseModel):
    id: str
    name: str
    description: str
    available: bool
    version: str = ""
    languages: list[str] = []
    best_for: str = ""


class HealthResponse(BaseModel):
    status: str = "ok"
    app: str = "DocuMind OCR Studio"
    version: str = "1.0.0"
    engines: dict[str, bool] = {}
    data_dir: str = ""
