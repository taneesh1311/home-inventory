FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 INVENTORY_DATA=/data
WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng poppler-utils fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN groupadd --gid 10001 inventory && useradd --uid 10001 --gid 10001 --no-create-home inventory \
    && mkdir -p /data /app/staticfiles \
    && INVENTORY_DATA=/tmp/inventory-build INVENTORY_SECRET_KEY=static-build-only python manage.py collectstatic --noinput \
    && chown inventory:inventory /data
USER 10001:10001
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "4", "--timeout", "120", "config.wsgi:application"]
