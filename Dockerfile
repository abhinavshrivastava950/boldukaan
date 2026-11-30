FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BOLDUKAAN_DB=/data/boldukaan.db \
    BOLDUKAAN_FRONTEND=/app/frontend

WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/app backend/app
COPY backend/tests/phrases.tsv backend/tests/phrases.tsv
COPY backend/evals/phrases_devanagari.tsv backend/evals/phrases_devanagari.tsv
COPY frontend frontend

RUN useradd --create-home shop && mkdir -p /data && chown shop /data
USER shop

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"

CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
