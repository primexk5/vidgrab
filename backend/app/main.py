"""VidGrab API: metadata lookup, download jobs and file streaming."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import yt_dlp
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import get_settings
from .downloader import (
    EXTENSIONS,
    SPOTIFY_AUDIO_BITRATE_KBPS,
    fetch_spotify_track,
    get_media_info,
    parse_format_id,
    warm_youtube_proxies,
)
from .errors import APIError
from .files import build_file_response
from .ratelimit import RateLimiter, rate_limit_dependency
from .schemas import (
    CancelResponse,
    DownloadAccepted,
    DownloadRequest,
    ErrorResponse,
    HealthResponse,
    InfoRequest,
    JobStatusResponse,
    MediaInfoResponse,
    public_job_status,
)
from .security import detect_platform, validate_media_url
from .storage import JobStore, create_redis_client
from .tasks import cleanup_expired_files, process_download

logger = logging.getLogger(__name__)

JOB_ID_RE = re.compile(r"^[a-f0-9]{32}$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.ensure_dirs()
    client = create_redis_client(settings.redis_url)
    store = JobStore(client, settings.job_ttl_seconds, settings.file_ttl_seconds)
    app.state.store = store
    app.state.rate_limiter = RateLimiter(store, settings.rate_limit_window_seconds)

    stop_cleanup = threading.Event()
    if settings.inline_jobs:
        def _cleanup_loop() -> None:
            while not stop_cleanup.wait(60.0):
                try:
                    cleanup_expired_files.run()
                except Exception:  # noqa: BLE001 - never kill the API over cleanup
                    logger.warning("Inline cleanup failed", exc_info=True)

        threading.Thread(target=_cleanup_loop, daemon=True, name="vidgrab-cleanup").start()

    # On hosted/cloud instances (Render etc.) YouTube bot-checks the server IP, so
    # prepare the public-proxy cache in the background while the app starts serving.
    on_hosted_platform = bool(os.getenv("RENDER") or os.getenv("RENDER_SERVICE_ID")) or settings.trust_proxy_headers
    if settings.ytdlp_public_proxies and on_hosted_platform and not settings.ytdlp_proxy:
        threading.Thread(target=warm_youtube_proxies, args=(settings,), daemon=True, name="vidgrab-warmup").start()

    try:
        yield
    finally:
        stop_cleanup.set()
        client.close()


app = FastAPI(
    title="VidGrab API",
    version="1.0.0",
    description="Backend for the VidGrab Android app. Only YouTube, Facebook and TikTok links are supported.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "Content-Range", "Accept-Ranges", "Content-Length"],
)


# --------------------------------------------------------------------------- #
# Error handling: every error is returned as {"error": {"code", "message"}}
# --------------------------------------------------------------------------- #
@app.exception_handler(APIError)
async def api_error_handler(_request: Request, exc: APIError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.to_dict(), headers=exc.headers or None)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    if errors:
        first = errors[0]
        location = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
        message = f"{location}: {first.get('msg', 'Invalid value')}" if location else str(first.get("msg", "Invalid request"))
    else:
        message = "Invalid request."
    return JSONResponse(status_code=422, content={"error": {"code": "invalid_request", "message": message}})


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
    code = "not_found" if exc.status_code == 404 else "http_error"
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": code, "message": detail}},
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled API error", exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "internal_error", "message": "Something went wrong on the server. Please try again."}},
    )


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _store(request: Request) -> JobStore:
    return request.app.state.store


def _require_job_id(job_id: str) -> str:
    if not JOB_ID_RE.fullmatch(job_id):
        raise APIError("job_not_found", "This download job was not found or has expired.", 404)
    return job_id


def _resolve_download_path(raw_path: str | None) -> Path | None:
    """Return the path of a finished file only if it lives in the downloads dir."""
    if not raw_path:
        return None
    try:
        downloads_dir = get_settings().downloads_dir.resolve()
        path = Path(raw_path).resolve()
    except OSError:
        return None
    if path.parent != downloads_dir:
        logger.warning("Refusing to serve file outside downloads dir: %s", raw_path)
        return None
    return path


def _job_file_exists(job: dict[str, Any]) -> bool:
    path = _resolve_download_path(job.get("file_path"))
    return bool(path and path.is_file())


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@app.get("/", tags=["meta"])
def root() -> dict[str, str]:
    return {"name": get_settings().app_name, "version": "1.0.0", "docs": "/docs", "health": "/health"}


@app.api_route("/health", methods=["GET", "HEAD"], response_model=HealthResponse, tags=["meta"])
def health(request: Request) -> dict[str, Any]:
    store = _store(request)
    redis_ok = store.ping()
    ffmpeg_ok = shutil.which("ffmpeg") is not None
    return {
        "status": "ok" if redis_ok and ffmpeg_ok else "degraded",
        "redis": redis_ok,
        "ffmpeg": ffmpeg_ok,
        "yt_dlp": yt_dlp.version.__version__,
        "version": "1.0.0",
    }


@app.post(
    "/info",
    response_model=MediaInfoResponse,
    responses={422: {"model": ErrorResponse}, 429: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
    dependencies=[rate_limit_dependency("info", "info_rate_limit")],
    tags=["media"],
)
def info(payload: InfoRequest) -> dict[str, Any]:
    url = validate_media_url(payload.url)
    return get_media_info(url, get_settings())


def _mark_job_crashed(store: JobStore, job_id: str) -> None:
    """Mark an inline job as failed if its process died (e.g. OOM) before finishing."""
    try:
        job = store.get_job(job_id)
        if not job or job.get("status") not in ("queued", "downloading", "processing"):
            return
        store.update_job(
            job_id,
            status="failed",
            stage="Failed",
            error={
                "code": "download_failed",
                "message": "The download worker stopped unexpectedly (the server may be low on memory). Please try again.",
            },
            updated_at=time.time(),
            ttl=get_settings().job_ttl_seconds,
        )
    except Exception:  # noqa: BLE001
        logger.warning("Could not mark crashed job %s as failed", job_id, exc_info=True)


@app.post(
    "/download",
    response_model=DownloadAccepted,
    status_code=202,
    responses={
        422: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    dependencies=[rate_limit_dependency("download", "download_rate_limit")],
    tags=["downloads"],
)
def create_download(payload: DownloadRequest, request: Request) -> dict[str, str]:
    url = validate_media_url(payload.url)
    kind, height = parse_format_id(payload.format_id)
    platform = detect_platform(url)
    store = _store(request)
    job_id = uuid.uuid4().hex
    now = time.time()
    record: dict[str, Any] = {
        "id": job_id,
        "url": url,
        "platform": platform,
        "format_id": payload.format_id,
        "kind": kind,
        "quality": height if height is not None else "192kbps",
        "status": "queued",
        "progress": 0,
        "stage": "Queued",
        "created_at": now,
        "updated_at": now,
    }

    if platform == "spotify":
        if kind != "audio" or payload.format_id != "mp3":
            raise APIError("invalid_format", "Spotify tracks can only be downloaded as MP3.", 422)
        track = fetch_spotify_track(url, get_settings())
        artists = ", ".join(track["artists"])
        url = track["url"]
        record.update(
            {
                "url": url,
                "format_id": "mp3",
                "kind": "audio",
                "quality": f"{SPOTIFY_AUDIO_BITRATE_KBPS}kbps",
                "title": track["title"],
                "artists": artists,
                "thumbnail": track["thumbnail"] or "",
                "duration": float(track["duration"] or 0),
                "year": track["year"] or "",
                "search_query": track["search_query"],
            }
        )

    def _run_inline_job() -> None:
        # Each job runs in its own short-lived process so yt-dlp/ffmpeg memory is
        # returned to the OS when it finishes (important on 512 MB instances).
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "app.job_runner", job_id],
                cwd=str(Path(__file__).resolve().parent.parent),
                env=os.environ.copy(),
            )
            returncode = proc.wait()
        except Exception:  # noqa: BLE001
            logger.exception("Inline download job %s could not start", job_id)
            _mark_job_crashed(store, job_id)
            return
        if returncode != 0:
            logger.error("Inline download job %s exited with code %s", job_id, returncode)
            _mark_job_crashed(store, job_id)

    try:
        store.create_job(job_id, record)
        if get_settings().inline_jobs:
            threading.Thread(target=_run_inline_job, daemon=True, name=f"vidgrab-job-{job_id[:8]}").start()
        else:
            process_download.apply_async(args=[job_id], task_id=job_id)
    except Exception as exc:  # noqa: BLE001 - broker/Redis failures
        logger.exception("Could not enqueue download job")
        try:
            store.delete_job(job_id)
        except Exception:  # noqa: BLE001
            logger.warning("Could not clean up job %s after enqueue failure", job_id, exc_info=True)
        raise APIError("queue_unavailable", "The download queue is temporarily unavailable. Please try again.", 503) from exc

    return {"job_id": job_id, "status": "queued"}


@app.get(
    "/status/{job_id}",
    response_model=JobStatusResponse,
    responses={404: {"model": ErrorResponse}},
    dependencies=[rate_limit_dependency("status", "status_rate_limit")],
    tags=["downloads"],
)
def job_status(job_id: str, request: Request) -> dict[str, Any]:
    _require_job_id(job_id)
    job = _store(request).get_job(job_id)
    if not job:
        raise APIError("job_not_found", "This download job was not found or has expired.", 404)
    return public_job_status(job, _job_file_exists(job))


@app.get(
    "/file/{job_id}",
    responses={
        200: {"content": {"video/mp4": {}, "audio/mpeg": {}}},
        206: {"description": "Partial content for resumed downloads"},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        416: {"description": "Requested range not satisfiable"},
    },
    dependencies=[rate_limit_dependency("file", "file_rate_limit")],
    tags=["downloads"],
)
def download_file(job_id: str, request: Request) -> Response:
    _require_job_id(job_id)
    job = _store(request).get_job(job_id)
    if not job:
        raise APIError("job_not_found", "This file was not found or has already expired.", 404)
    if job.get("status") in ("queued", "downloading", "processing"):
        raise APIError("job_not_ready", "The file is still being prepared. Check the status and try again.", 409)
    if job.get("status") == "cancelled":
        raise APIError("job_cancelled", "This download was cancelled.", 410)
    if job.get("status") != "completed":
        raise APIError("job_not_ready", "This download did not complete.", 409)

    path = _resolve_download_path(job.get("file_path"))
    if path is None or not path.is_file():
        raise APIError("file_expired", "This file has expired and was removed from the server.", 404)

    filename = str(job.get("filename") or f"vidgrab.{EXTENSIONS.get(str(job.get('kind')), 'mp4')}")
    media_type = str(job.get("mime_type") or "application/octet-stream")
    return build_file_response(path, filename, media_type, request.headers.get("range"))


@app.delete(
    "/download/{job_id}",
    response_model=CancelResponse,
    responses={404: {"model": ErrorResponse}},
    dependencies=[rate_limit_dependency("download", "download_rate_limit")],
    tags=["downloads"],
)
def cancel_download(job_id: str, request: Request) -> dict[str, str]:
    _require_job_id(job_id)
    store = _store(request)
    job = store.get_job(job_id)
    if not job:
        raise APIError("job_not_found", "This download job was not found or has already expired.", 404)

    status = job.get("status")
    if status == "completed":
        path = _resolve_download_path(job.get("file_path"))
        if path and path.is_file():
            try:
                path.unlink()
            except OSError:
                logger.warning("Could not delete file for cancelled job %s", job_id, exc_info=True)
        store.delete_job(job_id)
    elif status in ("queued", "downloading", "processing"):
        store.set_cancel_flag(job_id, ttl=7200)
        store.update_job(job_id, status="cancelled", stage="Cancelled", updated_at=time.time(), ttl=300)
    else:
        store.delete_job(job_id)

    return {"job_id": job_id, "status": "cancelled"}
