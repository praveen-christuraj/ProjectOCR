"""Exporters: TXT, DOCX, XLSX, PDF (searchable), JSON, Markdown, CSV.

Docling-style structured output: headings, paragraphs, lists and tables
are preserved — not just a flat text dump.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime

from ..models import DocumentResult


def _page_text(doc: DocumentResult) -> str:
    parts: list[str] = []
    for page in doc.pages:
        parts.append(f"===== Page {page.page_number} =====")
        if page.blocks:
            for b in page.blocks:
                if b.type == "heading":
                    parts.append(f"\n{b.text}\n")
                elif b.type == "list":
                    parts.append(f"• {b.text}")
                else:
                    parts.append(b.text)
        else:
            parts.append(page.text)
        parts.append("")
    return "\n".join(parts).strip()


# ── TXT ────────────────────────────────────────────────────────────────────
def to_txt(doc: DocumentResult) -> bytes:
    header = (
        f"{doc.filename}\n"
        f"Extracted with DocuMind OCR Studio | Engine: {doc.engine_used} | "
        f"Lang: {doc.language} | {doc.stats.page_count} page(s)\n"
        f"{'=' * 60}\n\n"
    )
    return (header + _page_text(doc) + "\n").encode("utf-8")


# ── Markdown (Docling-style) ───────────────────────────────────────────────
def _md_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    def esc(c: str) -> str:
        return c.replace("|", "\\|").replace("\n", " ")
    header = rows[0]
    lines = ["| " + " | ".join(esc(c) for c in header) + " |"]
    lines.append("| " + " | ".join("---" for _ in header) + " |")
    for r in rows[1:]:
        lines.append("| " + " | ".join(esc(c) for c in r) + " |")
    return "\n".join(lines)


def to_markdown(doc: DocumentResult) -> bytes:
    out: list[str] = [f"# {doc.filename}", ""]
    for page in doc.pages:
        out.append(f"<!-- Page {page.page_number} -->")
        for b in page.blocks:
            if b.type == "heading":
                out.append(f"\n## {b.text}\n")
            elif b.type == "list":
                out.append(f"- {b.text}")
            elif b.type in ("caption", "table_caption"):
                out.append(f"*{b.text}*")
            else:
                out.append(b.text)
        if not page.blocks:
            out.append(page.text)
        out.append("")
    if doc.tables:
        out.append("\n## Extracted Tables\n")
        for idx, t in enumerate(doc.tables, 1):
            out.append(f"\n### Table {idx} (Page {t.page})\n")
            out.append(_md_table(t.rows))
            out.append("")
    return "\n".join(out).encode("utf-8")


# ── JSON ───────────────────────────────────────────────────────────────────
def to_json(doc: DocumentResult) -> bytes:
    return json.dumps(doc.model_dump(mode="json"), indent=2, ensure_ascii=False).encode("utf-8")


# ── CSV (first table, or all tables concatenated) ──────────────────────────
def to_csv(doc: DocumentResult) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    if not doc.tables:
        w.writerow(["text"])
        for page in doc.pages:
            text = page.text
            w.writerow(["'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text])
    else:
        for idx, t in enumerate(doc.tables):
            if idx > 0:
                w.writerow([])
                w.writerow([f"--- Table {idx + 1} (Page {t.page}) ---"])
            for row in t.rows:
                # Prevent spreadsheet applications from executing OCR text as formulas.
                w.writerow(["'" + cell if cell.lstrip().startswith(("=", "+", "-", "@")) else cell for cell in row])
    return buf.getvalue().encode("utf-8")


# ── DOCX ───────────────────────────────────────────────────────────────────
def to_docx(doc: DocumentResult) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    d = Document()
    style = d.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)

    title = d.add_heading(doc.filename, level=0)
    meta = d.add_paragraph(
        f"Extracted with DocuMind OCR Studio • Engine: {doc.engine_used} • "
        f"Language: {doc.language} • Pages: {doc.stats.page_count} • "
        f"Tables: {doc.stats.table_count} • Avg confidence: {doc.stats.avg_confidence:.1f}%"
    )
    meta.runs[0].font.size = Pt(8)
    meta.runs[0].font.color.rgb = RGBColor(0x66, 0x66, 0x66)

    for page in doc.pages:
        d.add_paragraph(f"— Page {page.page_number} —").runs[0].italic = True
        for b in page.blocks:
            if b.type == "heading":
                d.add_heading(b.text, level=1)
            elif b.type == "list":
                d.add_paragraph(b.text, style="List Bullet")
            elif b.type in ("caption", "table_caption"):
                p = d.add_paragraph(b.text)
                p.runs[0].italic = True
                p.runs[0].font.size = Pt(9)
            else:
                d.add_paragraph(b.text)
        if not page.blocks and page.text:
            d.add_paragraph(page.text)

    for idx, t in enumerate(doc.tables, 1):
        d.add_heading(f"Table {idx} (Page {t.page})", level=2)
        if not t.rows:
            continue
        table = d.add_table(rows=1, cols=len(t.rows[0]))
        table.style = "Light Grid Accent 1"
        hdr = table.rows[0].cells
        for j, val in enumerate(t.rows[0]):
            hdr[j].text = val
            for p in hdr[j].paragraphs:
                for r in p.runs:
                    r.bold = True
        for row in t.rows[1:]:
            cells = table.add_row().cells
            for j, val in enumerate(row):
                cells[j].text = val

    d.add_paragraph("")
    foot = d.add_paragraph(f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')} by DocuMind OCR Studio")
    foot.runs[0].font.size = Pt(8)
    foot.runs[0].font.color.rgb = RGBColor(0x99, 0x99, 0x99)
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER

    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


# ── XLSX (multi-sheet) ─────────────────────────────────────────────────────
def to_xlsx(doc: DocumentResult) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    header_fill = PatternFill("solid", fgColor="4F46E5")
    header_font = Font(bold=True, color="FFFFFF", size=10)
    title_font = Font(bold=True, size=12, color="1E1B4B")

    # README
    ws = wb.active
    ws.title = "README"
    ws["A1"] = "DocuMind OCR Studio — Extraction Report"
    ws["A1"].font = title_font
    info = [
        ("File", doc.filename),
        ("Engine requested", doc.engine_requested),
        ("Engine used", doc.engine_used),
        ("Language", doc.language),
        ("DPI", str(doc.dpi)),
        ("Pages", str(doc.stats.page_count)),
        ("Words", str(doc.stats.word_count)),
        ("Tables", str(doc.stats.table_count)),
        ("Avg confidence", f"{doc.stats.avg_confidence:.1f}%"),
        ("Processing time", f"{doc.stats.processing_time_sec:.1f}s"),
        ("Generated", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    ]
    for i, (k, v) in enumerate(info, start=3):
        ws.cell(row=i, column=1, value=k).font = Font(bold=True)
        ws.cell(row=i, column=2, value=v)
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 40

    # Text sheet
    ws2 = wb.create_sheet("Text")
    ws2["A1"] = "Extracted Text"
    ws2["A1"].font = title_font
    ws2.append(["Page", "Text"])
    for page in doc.pages:
        # Excel cells are limited to 32,767 characters; preserve all content in chunks.
        for offset in range(0, max(len(page.text), 1), 32000):
            ws2.append([page.page_number, page.text[offset:offset + 32000]])
            ws2.cell(ws2.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")
    ws2.column_dimensions["A"].width = 12
    ws2.column_dimensions["B"].width = 100

    # Table sheets
    for idx, t in enumerate(doc.tables, 1):
        ws_t = wb.create_sheet(f"Table_{idx}")
        ws_t.cell(row=1, column=1, value=f"Table {idx} — Page {t.page} (method: {t.method}, conf: {t.confidence:.0f}%)")
        ws_t.cell(row=1, column=1).font = Font(italic=True, size=9, color="666666")
        for r, row in enumerate(t.rows, start=2):
            for c, val in enumerate(row, start=1):
                cell = ws_t.cell(row=r, column=c, value=val)
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                if r == 2:
                    cell.fill = header_fill
                    cell.font = header_font
        for c in range(1, (max(len(r) for r in t.rows) if t.rows else 1) + 1):
            ws_t.column_dimensions[get_column_letter(c)].width = 22

    # Metadata
    ws3 = wb.create_sheet("Metadata")
    ws3["A1"] = "Document Metadata"
    ws3["A1"].font = title_font
    for i, (k, v) in enumerate(doc.metadata.items(), start=2):
        ws3.cell(row=i, column=1, value=str(k)).font = Font(bold=True)
        ws3.cell(row=i, column=2, value=str(v))
    ws3.column_dimensions["A"].width = 24
    ws3.column_dimensions["B"].width = 50

    # Raw words
    ws4 = wb.create_sheet("Raw_Words")
    ws4.append(["Page", "Word", "Confidence %", "X0", "Y0", "X1", "Y1"])
    for cell in ws4[1]:
        cell.fill = header_fill
        cell.font = header_font
    for page in doc.pages:
        for w in page.words:
            ws4.append([page.page_number, w.text, round(w.conf, 1), round(w.x0, 1), round(w.y0, 1), round(w.x1, 1), round(w.y1, 1)])
    ws4.column_dimensions["B"].width = 30

    # Treat document content as text, never as spreadsheet formulas.
    for sheet in wb:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── Searchable PDF (OCRmyPDF-style overlay) ────────────────────────────────
def to_searchable_pdf(doc: DocumentResult, source_pdf_path: str | None) -> bytes:
    """Overlay invisible OCR text on original pages using PyMuPDF."""
    import fitz  # PyMuPDF

    if not source_pdf_path:
        raise ValueError("The original document is required for PDF export")
    src = fitz.open(source_pdf_path)
    try:
        if src.is_pdf:
            out = fitz.open()
            out.insert_pdf(src)
        else:
            out = fitz.open("pdf", src.convert_to_pdf())
    finally:
        src.close()

    # Reverse preprocessing rotation, then map render pixels to the source page.
    import math
    for page_res in doc.pages:
        if page_res.page_number - 1 >= len(out) or page_res.engine.startswith("native"):
            continue
        page = out[page_res.page_number - 1]
        width = page_res.image_width or page.rect.width * doc.dpi / 72
        height = page_res.image_height or page.rect.height * doc.dpi / 72
        angle = math.radians(page_res.deskew_angle)
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        cx, cy = width / 2, height / 2
        for w in page_res.words:
            if not w.text.strip():
                continue
            # Invert OpenCV's rotation about the centre of the rendered page.
            x, y = w.x0 - cx, w.y1 - cy
            px = (cos_a * x - sin_a * y + cx) * page.rect.width / width
            py = (sin_a * x + cos_a * y + cy) * page.rect.height / height
            font_size = max(4.0, (w.y1 - w.y0) * page.rect.height / height * 0.8)
            try:
                page.insert_text((px, py), w.text, fontsize=font_size, render_mode=3)
            except Exception:
                continue
    buf = io.BytesIO()
    out.save(buf, garbage=4, deflate=True)
    out.close()
    return buf.getvalue()


EXPORTERS = {
    "txt": (to_txt, "text/plain; charset=utf-8", ".txt"),
    "md": (to_markdown, "text/markdown; charset=utf-8", ".md"),
    "json": (to_json, "application/json", ".json"),
    "csv": (to_csv, "text/csv; charset=utf-8", ".csv"),
    "docx": (to_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
    "xlsx": (to_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    # pdf handled specially (needs source path)
}


def export(doc: DocumentResult, fmt: str, source_pdf_path: str | None = None) -> tuple[bytes, str, str]:
    fmt = fmt.lower()
    if fmt == "pdf":
        data = to_searchable_pdf(doc, source_pdf_path)
        return data, "application/pdf", ".pdf"
    if fmt not in EXPORTERS:
        raise ValueError(f"Unsupported format: {fmt}")
    fn, mime, ext = EXPORTERS[fmt]
    return fn(doc), mime, ext
