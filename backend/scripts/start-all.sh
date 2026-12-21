#!/bin/sh
# Single-container startup for PaaS platforms that run one service (Render, Railway, Fly.io, ...).
# Starts Redis, the Celery worker (with embedded beat) and the FastAPI app in the same
# container, so the API and worker share /data for finished downloads.
set -e

export DATA_DIR="${DATA_DIR:-/data}"
export REDIS_PORT="${REDIS_PORT:-6379}"
# Limit glibc malloc arenas: multithreaded yt-dlp/node work on a small instance otherwise
# retains a lot of RSS in the API process.
export MALLOC_ARENA_MAX="${MALLOC_ARENA_MAX:-2}"
mkdir -p "$DATA_DIR/downloads" "$DATA_DIR/tmp" "$DATA_DIR/redis"

if [ "${AUTO_UPDATE_YTDLP:-0}" = "1" ]; then
  echo "[start-all] Upgrading yt-dlp..."
  pip install --no-cache-dir --quiet --upgrade "yt-dlp[default]" \
    || echo "[start-all] WARNING: yt-dlp upgrade failed; using the installed version"
fi

echo "[start-all] Starting Redis on 127.0.0.1:${REDIS_PORT}..."
redis-server \
  --port "$REDIS_PORT" \
  --bind 127.0.0.1 \
  --save "" \
  --appendonly no \
  --dir "$DATA_DIR/redis" \
  --pidfile "$DATA_DIR/redis/redis.pid" \
  --logfile "$DATA_DIR/redis/redis.log" \
  --daemonize yes

export REDIS_URL="${REDIS_URL:-redis://127.0.0.1:${REDIS_PORT}/0}"

i=0
while [ "$i" -lt 40 ]; do
  if redis-cli -p "$REDIS_PORT" ping >/dev/null 2>&1; then
    break
  fi
  i=$((i + 1))
  sleep 0.5
done

export INLINE_JOBS="${INLINE_JOBS:-1}"
if [ "$INLINE_JOBS" = "1" ]; then
  echo "[start-all] Download jobs run inside the API process (INLINE_JOBS=1, no Celery worker)"
else
  echo "[start-all] Starting Celery worker with embedded beat..."
  celery -A app.tasks worker \
    --loglevel=INFO \
    --pool=solo \
    --beat \
    --schedule=/tmp/celerybeat-schedule &
fi

echo "[start-all] Starting API on 0.0.0.0:${PORT:-8000}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
