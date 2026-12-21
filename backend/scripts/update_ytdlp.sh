#!/usr/bin/env bash
# Daily yt-dlp updater for VidGrab.
#
# Docker deployment : recreates the api and worker containers; their entrypoint
#                     upgrades yt-dlp inside the image venv, then starts them.
# Local deployment  : upgrades yt-dlp with the selected Python interpreter.
#                     Restart the API / worker afterwards to load it.
#
# Run manually or from cron (see backend/cron/ytdlp-update.cron).
set -euo pipefail

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${BACKEND_DIR}"

log() {
  printf '[%s] %s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*"
}

if command -v docker >/dev/null 2>&1 && docker compose ps --status running --services 2>/dev/null | grep -qx 'worker'; then
  log "Docker deployment detected; recreating api and worker to upgrade yt-dlp"
  AUTO_UPDATE_YTDLP=1 docker compose up -d --no-deps --force-recreate api worker
  sleep 3
  version="$(docker compose exec -T worker python -c 'import yt_dlp; print(yt_dlp.version.__version__)' 2>/dev/null || echo unknown)"
  log "yt-dlp update finished (worker reports version ${version})"
else
  PYTHON_BIN="${PYTHON_BIN:-python3}"
  log "Local deployment detected; upgrading yt-dlp with ${PYTHON_BIN}"
  "${PYTHON_BIN}" -m pip install --no-cache-dir --upgrade "yt-dlp[default]"
  version="$("${PYTHON_BIN}" -c 'import yt_dlp; print(yt_dlp.version.__version__)')"
  log "yt-dlp updated to ${version}. Restart the API and worker so they import it."
fi
