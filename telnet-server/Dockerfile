FROM python:3.12-slim AS wheels
WORKDIR /build
# Build a wheel only when a target architecture (e.g. arm/v7) lacks one.
COPY requirements.txt .
RUN pip wheel --only-binary=:all: --no-cache-dir --wheel-dir /wheels -r requirements.txt || \
    (apt-get update && apt-get install -y --no-install-recommends build-essential && \
     pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt)

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
COPY --from=wheels /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links /wheels -r requirements.txt && rm -rf /wheels
COPY server.py terminal.py wiki_service.py multivac.py retrieval.py knowledge.py console.py server.cfg ./
ENV PYTHONUNBUFFERED=1 GUESTBOOK_DB=/data/guestbook.db
RUN mkdir -p /data
EXPOSE 23
CMD ["python", "/app/server.py"]
