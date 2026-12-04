FROM python:3.13-slim
WORKDIR /opt/waterdesk
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY ingest.py policy.py server.py ./
COPY web ./web
CMD ["python", "server.py", "--host", "0.0.0.0", "--pack", "/data/Data_Pack.zip", "--db", "/state/waterdesk.sqlite"]

