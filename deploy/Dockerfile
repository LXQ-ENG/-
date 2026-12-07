# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai

WORKDIR /app

COPY app.py db.py README.md ./
COPY core ./core
COPY devices ./devices
COPY edge ./edge
COPY legacy ./legacy
COPY reports ./reports
COPY sql ./sql
COPY tools ./tools
COPY static ./static

RUN useradd -m chaxu && mkdir -p /data && chown -R chaxu:chaxu /data /app
USER chaxu

ENV CHAXU_DB=/data/chaxu.db
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=2)"

CMD ["python", "app.py"]
