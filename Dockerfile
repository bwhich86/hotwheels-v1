FROM python:3.11-slim

# System deps for OCR + barcode (optional but installed here for convenience)
RUN apt-get update && apt-get install -y --no-install-recommends     tesseract-ocr     libzbar0     && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy app
COPY . .

# Render provides PORT
ENV PYTHONUNBUFFERED=1

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000}"]
