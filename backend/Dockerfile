FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-hosny-amiri && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/backend

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY app ./app
COPY assets ./assets
COPY migrations ./migrations

RUN mkdir -p /srv/backend/storage /srv/backend/assets/backgrounds

EXPOSE 8000

# Override the command for the worker service:
#   python -m app.worker
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
