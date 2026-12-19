FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py terminal.py wiki_service.py server.cfg ./
EXPOSE 23
CMD ["python", "/app/server.py"]
