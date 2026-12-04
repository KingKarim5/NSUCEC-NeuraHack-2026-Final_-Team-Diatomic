FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    DATA_PACK_DIR=/app/Data_Pack DB_PATH=/app/data/nrw.db LOG_DIR=/app/logs
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY scripts ./scripts
COPY tests ./tests
COPY Data_Pack ./Data_Pack
RUN useradd -m -u 10001 nrw && mkdir -p /app/data /app/logs && chown -R nrw /app
USER nrw
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=2)"
# Single worker by design: SQLite + in-process snapshot cache (see docs/ARCHITECTURE.md).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
