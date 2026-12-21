#!/bin/sh
# Container entrypoint. When AUTO_UPDATE_YTDLP=1, API and worker containers
# upgrade yt-dlp before starting, so a daily `docker compose restart` (or the
# update script) is enough to pick up extractor fixes.
set -e

case "$*" in
  *uvicorn*|*worker*)
    if [ "${AUTO_UPDATE_YTDLP:-0}" = "1" ]; then
      echo "[entrypoint] Checking for a newer yt-dlp..."
      pip install --no-cache-dir --quiet --upgrade "yt-dlp[default]" \
        || echo "[entrypoint] WARNING: yt-dlp upgrade failed; starting with the installed version"
    fi
    ;;
esac

exec "$@"
