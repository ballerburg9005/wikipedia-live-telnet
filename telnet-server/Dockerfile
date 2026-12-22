FROM python:3.12-slim AS wheels
WORKDIR /build
# Build a wheel only when a target architecture (e.g. arm/v7) lacks one.
COPY requirements.txt .
RUN pip install --no-cache-dir pip==26.3.1 && pip wheel --no-deps --wheel-dir /wheels pip==26.3.1
RUN pip wheel --only-binary=:all: --no-cache-dir --wheel-dir /wheels -r requirements.txt || \
    (apt-get update && apt-get install -y --no-install-recommends build-essential libjpeg-dev zlib1g-dev libwebp-dev && \
     pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt)

FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils libwebp7 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
COPY --from=wheels /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links /wheels pip==26.3.1 -r requirements.txt && rm -rf /wheels
COPY server.py version.py terminal.py wiki_service.py research.py retrieval.py source_index.py hn_station.py singularity.py knowledge.py console.py stations.py media_station.py media_worker.py webp_codec.py board.py donations.py asmr_station.py weather_station.py observatory.py natural_earth_lines.json.gz retro_mono.py cga_codec.py sixel_codec.py server.cfg ./
ENV PYTHONUNBUFFERED=1 GUESTBOOK_DB=/data/guestbook.db
RUN mkdir -p /data
EXPOSE 23
CMD ["python", "/app/server.py"]
