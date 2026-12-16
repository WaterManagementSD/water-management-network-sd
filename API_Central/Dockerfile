FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir flask requests

COPY api_central.py .

EXPOSE 8080

ENV API_PORT=8080
ENV PYTHONUNBUFFERED=1

CMD ["python", "api_central.py"]