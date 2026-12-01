# syntax=docker/dockerfile:1
# ── Stage 1: build React frontend ──────────────────────────────────────────
FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ── Stage 2: Python backend + serve frontend ───────────────────────────────
FROM python:3.11-slim-bookworm AS backend

ARG INSTALL_PADDLE=true
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/app/data \
    HOME=/app/data \
    DEFAULT_ENGINE=auto \
    DEFAULT_DPI=300

# System deps: tesseract (OCRmyPDF-style), poppler (pdf tools), opencv libs
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    poppler-utils \
    ghostscript \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Optional: PaddleOCR stack (large — skip with --build-arg INSTALL_PADDLE=false)
COPY backend/requirements-optional.txt ./requirements-optional.txt
RUN if [ "$INSTALL_PADDLE" = "true" ]; then \
      pip install --no-cache-dir -r requirements.txt -r requirements-optional.txt; \
    fi

COPY backend/ ./

# Frontend build output → served as static files by FastAPI
COPY --from=frontend /app/frontend/dist /app/frontend/dist

RUN mkdir -p /app/data/jobs /app/data/uploads

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -f http://localhost:8000/api/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
