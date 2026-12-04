# Production Dockerfile for Theoria AI Backend (FastAPI + Manim + FFmpeg)
FROM python:3.12-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MPLCONFIGDIR=/tmp/matplotlib

WORKDIR /app

# System dependencies required for Manim (Cairo, Pango, FFmpeg, fonts) and psycopg2
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    pkg-config \
    libcairo2-dev \
    libpango1.0-dev \
    libffi-dev \
    ffmpeg \
    fontconfig \
    fonts-dejavu-core \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first for better layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend application and engine source
COPY app ./app
COPY engine ./engine

# Create non-root user and writable directories for runtime rendering/output
RUN groupadd --gid 10001 appgroup \
    && useradd --uid 10001 --gid appgroup --shell /usr/sbin/nologin --create-home appuser \
    && mkdir -p /app/output /tmp/matplotlib \
    && chown -R appuser:appgroup /app /tmp/matplotlib

USER appuser

EXPOSE 8000

# One Uvicorn worker per pod; scale horizontally via Kubernetes Deployment replicas / HPA
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
