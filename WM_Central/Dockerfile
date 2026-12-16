FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libc6-dev \
    librdkafka-dev \
    openssl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN pip install --no-cache-dir confluent-kafka flask cryptography requests

COPY WM_Central/ .
COPY WM_Registry/wm_registry.py .

RUN openssl req -x509 -newkey rsa:2048 -nodes \
    -keyout key.pem -out cert.pem -days 365 \
    -subj "/C=ES/ST=Alicante/L=Alicante/O=WaterManagement/CN=wm_central"

EXPOSE 5000 5001 8081

ENV SOCKET_PORT=5000
ENV REGISTRY_PORT=5001
ENV DB_FILE=/app/data/water_management.db
ENV PYTHONUNBUFFERED=1

CMD ["sh", "-c", "python wm_registry.py $REGISTRY_PORT & python wm_central.py $SOCKET_PORT $BROKER_ADDRESS"]