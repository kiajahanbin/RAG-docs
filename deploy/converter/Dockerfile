FROM python:3.14-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-fas tesseract-ocr-eng libreoffice-writer \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.lock ./
RUN python -m pip install --no-cache-dir -r requirements.lock
COPY app/ingestion/extract.py ./app/ingestion/extract.py
COPY app/ingestion/quality.py ./app/ingestion/quality.py
COPY app/retrieval/numeric_quality.py ./app/retrieval/numeric_quality.py
COPY app/retrieval/text.py ./app/retrieval/text.py
COPY scripts/converter_entry.py ./
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
USER 65534:65534
ENTRYPOINT ["python", "converter_entry.py"]
