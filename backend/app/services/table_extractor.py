"""Table extraction — img2table / Smart-OCR-Table-Extractor inspired.

Strategy (in order):
  1. pdfplumber vector tables (ruled lines) — most accurate for digital PDFs
  2. OCR word-grid grouping — cluster words by Y into rows, split by X gaps
  3. Deduplicate + header detection (first row heuristic)

Returns structured Tables ready for DOCX/XLSX/MD export.
"""
from __future__ import annotations

import logging
import uuid

from ..models import Table, Word
from .layout import group_words_into_lines

logger = logging.getLogger(__name__)


def _clean(cell: str) -> str:
    return " ".join(str(cell).split()).strip()


def _dedupe(tables: list[Table]) -> list[Table]:
    seen: set[tuple] = set()
    out: list[Table] = []
    for t in tables:
        key = (t.page, tuple(tuple(r) for r in t.rows[:3]))
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


def _detect_headers(rows: list[list[str]]) -> list[str]:
    """Heuristic: first row is header if it looks like labels (short, no digits-heavy)."""
    if len(rows) < 2:
        return []
    first = rows[0]
    # Header cells tend to be short words, not long sentences or pure numbers
    def looks_like_header(cell: str) -> bool:
        c = cell.strip()
        if not c:
            return False
        if len(c) > 40:
            return False
        # Pure numbers are data, not headers
        if c.replace(".", "").replace(",", "").replace("%", "").replace("-", "").isdigit():
            return False
        return True

    if sum(1 for c in first if looks_like_header(c)) >= max(1, len(first) // 2):
        return first
    return []


# ── Method 1: pdfplumber ───────────────────────────────────────────────────
def extract_tables_pdfplumber(pdf_path: str, max_pages: int | None = None) -> list[Table]:
    tables: list[Table] = []
    try:
        import pdfplumber
    except Exception as e:
        logger.warning("pdfplumber unavailable: %s", e)
        return tables
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for pno, page in enumerate(pdf.pages, start=1):
                if max_pages is not None and pno > max_pages:
                    break
                try:
                    raw_tables = page.extract_tables() or []
                except Exception:
                    raw_tables = []
                for raw in raw_tables:
                    rows = [[_clean(c or "") for c in row] for row in raw if row]
                    # Drop fully-empty rows/cols
                    rows = [r for r in rows if any(r)]
                    if len(rows) < 2 or max(len(r) for r in rows) < 2:
                        continue
                    # Pad to rectangular
                    maxc = max(len(r) for r in rows)
                    rows = [r + [""] * (maxc - len(r)) for r in rows]
                    tables.append(
                        Table(
                            id=f"t-{uuid.uuid4().hex[:8]}",
                            page=pno,
                            rows=rows,
                            headers=_detect_headers(rows),
                            confidence=95.0,
                            method="pdfplumber-lines",
                        )
                    )
    except Exception as e:
        logger.warning("pdfplumber extraction failed: %s", e)
    return tables


# ── Method 2: OCR word-grid ────────────────────────────────────────────────
def _split_line_into_cells(line_words: list[Word], x_gap: float = 18.0) -> list[str]:
    """Split a line of words into cells by horizontal gaps."""
    if not line_words:
        return []
    ordered = sorted(line_words, key=lambda w: w.x0)
    cells: list[list[str]] = [[ordered[0].text]]
    for prev_word, w in zip(ordered, ordered[1:]):
        gap = w.x0 - prev_word.x1
        if gap > x_gap:
            cells.append([w.text])
        else:
            cells[-1].append(w.text)
    return [" ".join(c) for c in cells]


def extract_tables_from_words(words: list[Word], page_number: int) -> list[Table]:
    """Detect tabular regions from OCR words: consecutive lines with ≥3 cells."""
    if len(words) < 12:
        return []
    lines = group_words_into_lines(words)
    # Build candidate rows
    candidate_rows: list[list[str]] = []
    row_is_tabular: list[bool] = []
    for line in lines:
        cells = _split_line_into_cells(line)
        candidate_rows.append(cells)
        row_is_tabular.append(len(cells) >= 3)

    tables: list[Table] = []
    # Find runs of ≥3 consecutive tabular rows
    i = 0
    while i < len(candidate_rows):
        if not row_is_tabular[i]:
            i += 1
            continue
        j = i
        while j < len(candidate_rows) and row_is_tabular[j]:
            j += 1
        run = candidate_rows[i:j]
        if len(run) >= 3:
            maxc = max(len(r) for r in run)
            # Only keep if column counts are reasonably consistent
            counts = [len(r) for r in run]
            if max(counts) - min(counts) <= 2:
                padded = [r + [""] * (maxc - len(r)) for r in run]
                # Avg confidence of words in these lines (approx)
                tables.append(
                    Table(
                        id=f"t-{uuid.uuid4().hex[:8]}",
                        page=page_number,
                        rows=padded,
                        headers=_detect_headers(padded),
                        confidence=72.0,
                        method="ocr-word-grid",
                    )
                )
        i = j
    return tables


def extract_all_tables(pdf_path: str | None, pages_words: dict[int, list[Word]]) -> list[Table]:
    """Combine pdfplumber + OCR-grid tables, deduped."""
    all_tables: list[Table] = []
    if pdf_path:
        all_tables.extend(extract_tables_pdfplumber(pdf_path, max(pages_words, default=0)))
    for pno, words in pages_words.items():
        # Skip OCR-grid if pdfplumber already found tables on this page
        if any(t.page == pno for t in all_tables):
            continue
        all_tables.extend(extract_tables_from_words(words, pno))
    return _dedupe(all_tables)
