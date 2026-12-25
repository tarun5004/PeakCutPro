# PeakCut: one image with the web server, the clip pipeline and ffmpeg.
FROM python:3.11-slim AS app

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates bzip2 fonts-noto-core fonts-noto-cjk fonts-noto-color-emoji \
 && rm -rf /var/lib/apt/lists/*
# yt-dlp needs a JavaScript runtime for YouTube
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY studio studio
COPY web web

ENV PEAKCUT_DATA=/data \
    PEAKCUT_HOST=0.0.0.0 \
    PEAKCUT_PORT=8765 \
    PEAKCUT_TRUST_PROXY=1 \
    PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=4)"
# the first start downloads the speech model into /data/models by itself (about 480 MB)
CMD ["python", "-m", "studio.server"]

# Opt in with a new volume or a volume already writable by UID 10001.
FROM app AS nonroot
RUN groupadd --gid 10001 peakcut \
 && useradd --uid 10001 --gid 10001 --home-dir /data --no-create-home peakcut \
 && install -d -o peakcut -g peakcut /data
USER peakcut

# The hosted Studio also supports multilingual transcription.
FROM nonroot AS studio
USER root
COPY requirements-asr.txt .
RUN pip install --no-cache-dir -r requirements-asr.txt azure-identity==1.25.2 azure-storage-blob==12.26.0 azure-storage-queue==12.14.1
USER peakcut

FROM python:3.11-slim AS azure-control
WORKDIR /app
RUN pip install --no-cache-dir httpx==0.28.1 azure-identity==1.25.2 azure-storage-blob==12.26.0 azure-storage-queue==12.14.1
COPY studio/azure_runtime.py .
USER 10001:10001

# Keep the existing Compose volume ownership contract.
FROM app AS compatibility
