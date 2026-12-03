# NightPDF - works on Hugging Face Spaces (Docker), Render, Railway, Fly.io or any VPS.
#   docker build -t nightpdf .                       (with Office -> PDF, ~1.2 GB image)
#   docker build -t nightpdf --build-arg WITH_OFFICE=0 .   (smaller, no Office -> PDF)
#   docker run -p 7860:7860 nightpdf
FROM python:3.12-slim

ARG WITH_OFFICE=1
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PORT=7860 DATA_DIR=/tmp/nightpdf \
    MAX_UPLOAD_MB=100 FILE_TTL_MIN=60 WORKERS=2 JOBS_PER_HOUR=60

RUN if [ "$WITH_OFFICE" = "1" ]; then \
      apt-get update && apt-get install -y --no-install-recommends \
        libreoffice-writer libreoffice-calc libreoffice-impress fonts-dejavu fonts-liberation fonts-noto-core \
      && rm -rf /var/lib/apt/lists/*; \
    fi

# Hugging Face runs containers as uid 1000
RUN useradd -m -u 1000 user
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=user . .
USER user
ENV HOME=/home/user

EXPOSE 7860
CMD ["sh", "-c", "uvicorn server:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
