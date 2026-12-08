# syntax=docker/dockerfile:1
# 构建上下文为仓库根目录：docker build -f src/deploy/Dockerfile .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai

WORKDIR /app

COPY src/app.py src/db.py ./
COPY src/core ./core
COPY src/devices ./devices
COPY src/edge ./edge
COPY src/legacy ./legacy
COPY src/reports ./reports
COPY src/jobs ./jobs
COPY src/sql ./sql
COPY src/tools ./tools
COPY src/static ./static

RUN useradd -m chaxu && mkdir -p /data && chown -R chaxu:chaxu /data /app
USER chaxu

ENV CHAXU_DB=/data/chaxu.db
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=2)"

CMD ["python", "app.py"]
