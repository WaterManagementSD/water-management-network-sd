FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    openssl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN pip install --no-cache-dir flask cryptography requests

COPY . .

RUN openssl req -x509 -newkey rsa:2048 -nodes \
    -keyout key.pem -out cert.pem -days 365 \
    -subj "/C=ES/ST=Alicante/L=Alicante/O=WaterManagement/CN=wm_registry"

EXPOSE 5001

ENV DB_FILE=/app/data/water_management.db
ENV PYTHONUNBUFFERED=1

ENTRYPOINT ["python", "wm_registry.py", "5001"]