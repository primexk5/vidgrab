FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    DATA_DIR=/data

# ffmpeg merges video/audio and converts to MP3. redis-server is used by the
# single-container start-all.sh entrypoint (Render/Railway/Fly). Node.js 22+ is
# required by current yt-dlp releases to solve YouTube's JavaScript challenges
# (without a JS runtime many YouTube/Spotify-matched downloads fail with HTTP 403).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates curl gnupg redis-server \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

# A venv owned by the runtime user lets the entrypoint upgrade yt-dlp in place.
RUN python -m venv /opt/venv
COPY requirements.txt /tmp/requirements.txt
RUN pip install --upgrade pip && pip install -r /tmp/requirements.txt && rm /tmp/requirements.txt

RUN useradd --create-home --uid 10001 appuser
WORKDIR /app
COPY app ./app
COPY scripts ./scripts
RUN chmod +x scripts/*.sh \
    && mkdir -p /data/downloads /data/tmp \
    && chown -R appuser:appuser /app /data /opt/venv \
    && chmod -R a+rX /opt/venv

USER appuser
EXPOSE 8000

ENTRYPOINT ["/app/scripts/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
