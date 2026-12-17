FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir requests

COPY wm_w.py .

ENV PYTHONUNBUFFERED=1

ENTRYPOINT ["python", "wm_w.py"]