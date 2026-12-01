"""Layout analysis — Docling/MinerU-inspired reading order & block classification.

Groups OCR words into lines → blocks, classifies headings/lists/captions
with heuristics (no ML model required, works with any OCR engine).
"""
from __future__ import annotations

import re

from ..models import Block, Word

_LIST_RE = re.compile(r"^\s*(?:[-•*▪◦]|\d+[.)]|[a-zA-Z][.)])\s+\S")
_CAPTION_RE = re.compile(r"^\s*(table|figure|fig\.|chart|image)\s*\d+", re.I)
_HEADING_HINTS = re.compile(
    r"^(abstract|introduction|conclusion|references|acknowledg|method|results|discussion|"
    r"background|overview|summary|appendix|chapter|section|table of contents)",
    re.I,
)


def group_words_into_lines(words: list[Word], y_tol: float = 8.0) -> list[list[Word]]:
    """Cluster words into lines by vertical overlap."""
    if not words:
        return []
    ordered = sorted(words, key=lambda w: (w.y0, w.x0))
    lines: list[list[Word]] = []
    current: list[Word] = [ordered[0]]
    for w in ordered[1:]:
        ref = current[0]
        # Same line if vertical centers are close
        if abs(w.y0 - ref.y0) <= y_tol or abs(w.y1 - ref.y1) <= y_tol:
            current.append(w)
        else:
            lines.append(sorted(current, key=lambda x: x.x0))
            current = [w]
    lines.append(sorted(current, key=lambda x: x.x0))
    return lines


def classify_line(text: str, words: list[Word], is_first_line: bool, page_height: float = 0) -> str:
    t = text.strip()
    if not t:
        return "unknown"
    if _CAPTION_RE.match(t):
        return "table_caption" if t.lower().startswith("table") else "caption"
    if _LIST_RE.match(t):
        return "list"
    if _HEADING_HINTS.match(t) and len(t) < 80:
        return "heading"
    # Short, title-case / ALL-CAPS lines near top → heading
    if len(t) <= 70 and is_first_line:
        alpha = [c for c in t if c.isalpha()]
        if alpha and (sum(1 for c in alpha if c.isupper()) / len(alpha) > 0.7):
            return "heading"
        if len(t.split()) <= 8 and not t.endswith((".", ",", ";", ":")):
            # Heuristic: short line at top of page, no terminal punctuation
            if page_height and words and words[0].y0 < page_height * 0.25:
                return "heading"
    if len(t) <= 60 and t.isupper() and len(t.split()) <= 10:
        return "heading"
    return "paragraph"


def build_blocks(words: list[Word], page_number: int, page_height: float = 0) -> tuple[list[Block], str]:
    """Return (blocks, plain_text) in reading order."""
    lines = group_words_into_lines(words)
    blocks: list[Block] = []
    text_lines: list[str] = []
    # Merge consecutive paragraph lines into one block for readability
    para_buffer: list[str] = []
    para_conf: list[float] = []

    def flush_para():
        if para_buffer:
            blocks.append(
                Block(
                    type="paragraph",
                    text=" ".join(para_buffer),
                    conf=sum(para_conf) / len(para_conf) if para_conf else 0,
                    page=page_number,
                )
            )
            para_buffer.clear()
            para_conf.clear()

    for i, line_words in enumerate(lines):
        line_text = " ".join(w.text for w in line_words).strip()
        if not line_text:
            continue
        text_lines.append(line_text)
        conf = sum(w.conf for w in line_words) / len(line_words) if line_words else 0
        btype = classify_line(line_text, line_words, i == 0, page_height)
        if btype == "paragraph":
            para_buffer.append(line_text)
            para_conf.append(conf)
        else:
            flush_para()
            blocks.append(Block(type=btype, text=line_text, conf=conf, page=page_number))
    flush_para()
    return blocks, "\n".join(text_lines)
