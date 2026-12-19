FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends openssl && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ollama_ai_server.py retrieval.py server.cfg entrypoint.sh ./
EXPOSE 50000
ENTRYPOINT ["/app/entrypoint.sh"]
