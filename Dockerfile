# Home Inventory hub: one container that runs the whole app (web, document reader, nightly backups,
# network discovery), like Home Assistant's container. Data lives in /data; nothing else needs keeping.
FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 INVENTORY_DATA=/data INVENTORY_PORT=8381
WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng poppler-utils fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
# cloudflared carries Away from home (Home Inventory Cloud); it only runs once that is turned on.
COPY --from=cloudflare/cloudflared:2026.11.2@sha256:55c7e3e8d89d5e8d20b75a82f3602cbf98e06db406e73e282073cfdc5a9a3af6 \
     /usr/local/bin/cloudflared /usr/local/bin/cloudflared
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN groupadd --gid 10001 inventory && useradd --uid 10001 --gid 10001 --no-create-home inventory \
    && mkdir -p /data /app/staticfiles \
    && INVENTORY_DATA=/tmp/inventory-build INVENTORY_SECRET_KEY=static-build-only python manage.py collectstatic --noinput \
    && chown inventory:inventory /data
USER 10001:10001
VOLUME ["/data"]
EXPOSE 8381
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/hub/info' % os.environ.get('INVENTORY_PORT', '8381'), timeout=4)"
CMD ["python", "-m", "inventory_hub"]
