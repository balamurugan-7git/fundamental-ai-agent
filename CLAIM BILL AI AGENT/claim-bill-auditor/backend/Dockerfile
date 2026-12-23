FROM python:3.12-slim

WORKDIR /app

# Install system Tesseract OCR binary required by pytesseract for scanned PDFs
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY data/raw/policies ./data/raw/policies
COPY data/raw/synthetic_claims ./data/raw/synthetic_claims

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
