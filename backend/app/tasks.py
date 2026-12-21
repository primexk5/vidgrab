"""Celery worker: downloads media with yt-dlp and serves finished files for one hour."""

from __future__ import annotations

import logging
import os
import shutil
import time
from pathlib import Path
from typing import Any

import yt_dlp
from celery import Celery
from celery.signals import worker_ready
from yt_dlp.utils import DownloadError

from .config import get_settings
from .downloader import (
    MIME_TYPES,
    SPOTIFY_AUDIO_BITRATE_KBPS,
    available_js_runtimes,
    build_download_filename,
    build_download_options,
    download_youtube_info,
    extract_youtube_info,
    find_output_file,
    resolve_spotify_audio_sources,
    tag_mp3_file,
    translate_ytdlp_error,
)
from .errors import APIError
from .storage import JobStore, create_redis_client

logger = logging.getLogger(__name__)

_bootstrap_settings = get_settings()

celery_app = Celery("vidgrab", broker=_bootstrap_settings.redis_url)
celery_app.conf.update(
    task_default_queue="downloads",
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    task_track_started=True,
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "cleanup-expired-files": {
            "task": "app.tasks.cleanup_expired_files",
            "schedule": 60.0,
        }
    },
)

_store: JobStore | None = None


def get_store() -> JobStore:
    global _store
    if _store is None:
        settings = get_settings()
        client = create_redis_client(settings.redis_url)
        _store = JobStore(client, settings.job_ttl_seconds, settings.file_ttl_seconds)
    return _store


class DownloadCancelled(Exception):
    """Raised inside yt-dlp hooks when the API marked a job as cancelled."""


def _clear_workdir(workdir: Path) -> None:
    """Remove leftover files from a failed Spotify match attempt."""
    for child in workdir.iterdir():
        try:
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not clean %s", child, exc_info=True)


class ProgressReporter:
    """Translates yt-dlp download and post-processing hooks into job updates."""

    DOWNLOAD_START = 3.0
    DOWNLOAD_END = 78.0
    PROCESS_START = 84.0
    PROCESS_END = 92.0

    def __init__(self, store: JobStore, job_id: str, platform: str) -> None:
        self.store = store
        self.job_id = job_id
        self.platform = platform
        self.download_stage = "Downloading matched audio" if platform == "spotify" else f"Downloading from {platform}"
        self.progress = 0.0
        self.last_written = 0.0
        self.last_write_time = 0.0
        self.last_cancel_check = 0.0

    def check_cancelled(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self.last_cancel_check < 0.5:
            return
        self.last_cancel_check = now
        if self.store.is_cancelled(self.job_id):
            raise DownloadCancelled()

    def _publish(self, progress: float, stage: str, status: str = "downloading", force: bool = False) -> None:
        now = time.monotonic()
        new_progress = max(self.progress, round(min(max(progress, 0.0), 100.0), 1))
        self.progress = new_progress
        delta = new_progress - self.last_written
        if not force and now - self.last_write_time < 0.6 and delta < 2.0:
            return
        self.last_write_time = now
        self.last_written = new_progress
        try:
            self.store.update_job(
                self.job_id,
                status=status,
                progress=int(round(new_progress)),
                stage=stage,
                updated_at=time.time(),
            )
        except Exception:  # noqa: BLE001 - progress updates must never kill the download
            logger.warning("Could not update progress for job %s", self.job_id, exc_info=True)

    def on_progress(self, data: dict[str, Any]) -> None:
        self.check_cancelled()
        status = data.get("status")
        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            downloaded = data.get("downloaded_bytes") or 0
            if total and total > 0:
                fraction = min(max(downloaded / total, 0.0), 1.0)
            elif data.get("fragment_count"):
                fraction = min(max((data.get("fragment_index") or 0) / data["fragment_count"], 0.0), 1.0)
            else:
                fraction = 0.0
            progress = self.DOWNLOAD_START + fraction * (self.DOWNLOAD_END - self.DOWNLOAD_START - 2.0)
            self._publish(progress, self.download_stage)
        elif status == "finished":
            self._publish(self.DOWNLOAD_END, self.download_stage)
        elif status == "error":
            self.check_cancelled(force=True)

    def on_postprocessor(self, data: dict[str, Any]) -> None:
        self.check_cancelled(force=True)
        name = str(data.get("postprocessor") or "")
        status = data.get("status")
        if "ExtractAudio" in name:
            label = "Converting to MP3"
        elif "Merger" in name:
            label = "Merging audio and video"
        elif "Remux" in name:
            label = "Remuxing to MP4"
        else:
            label = "Processing media"

        if status == "started":
            self._publish(self.PROCESS_START, label, status="processing", force=True)
        elif status == "processing":
            self._publish((self.PROCESS_START + self.PROCESS_END) / 2, label, status="processing")
        elif status == "finished":
            self._publish(self.PROCESS_END, label, status="processing")


def _fail_job(store: JobStore, job_id: str, error: APIError) -> None:
    settings = get_settings()
    try:
        if store.is_cancelled(job_id):
            return
        store.update_job(
            job_id,
            status="failed",
            stage="Failed",
            error={"code": error.code, "message": error.message},
            updated_at=time.time(),
            ttl=settings.job_ttl_seconds,
        )
    except Exception:  # noqa: BLE001
        logger.exception("Could not mark job %s as failed", job_id)


@celery_app.task(bind=True, name="app.tasks.process_download")
def process_download(self, job_id: str) -> None:  # noqa: ARG001 - bind gives access to the task
    settings = get_settings()
    store = get_store()
    job = store.get_job(job_id)
    if not job:
        logger.info("Job %s no longer exists; skipping", job_id)
        return

    if job.get("status") == "cancelled" or store.is_cancelled(job_id):
        store.update_job(job_id, status="cancelled", stage="Cancelled", ttl=300)
        return

    settings.ensure_dirs()
    workdir: Path = settings.tmp_dir / job_id
    shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True, exist_ok=True)

    platform = str(job.get("platform") or "source")
    kind = str(job.get("kind") or "video")
    reporter = ProgressReporter(store, job_id, platform)

    try:
        store.update_job(
            job_id,
            status="downloading",
            progress=1,
            stage=f"Starting download from {platform}",
            started_at=time.time(),
            updated_at=time.time(),
        )
        info: dict[str, Any] = {}
        is_spotify = platform == "spotify"

        if is_spotify:
            # Spotify audio is DRM-protected: find the best matching public audio
            # source for the track, convert it to MP3 320 and tag it with Spotify metadata.
            store.update_job(job_id, progress=2, stage="Finding matching audio", updated_at=time.time())
            artists_text = str(job.get("artists") or "").strip()
            track_title = str(job.get("title") or "Spotify track").strip()
            search_query = str(job.get("search_query") or "").strip() or " ".join(
                part for part in (artists_text, track_title, "audio") if part
            )
            expected_duration = int(float(job.get("duration") or 0))
            candidate_urls = resolve_spotify_audio_sources(search_query, expected_duration, settings)
            reporter.check_cancelled(force=True)

            # Try the best match first; fall back to the next-best candidates if a
            # source is restricted or fails mid-download (e.g. HTTP 403 on one video).
            last_error: APIError | None = None
            info = {}
            for attempt, source_url in enumerate(candidate_urls, start=1):
                reporter.check_cancelled(force=True)
                _clear_workdir(workdir)
                logger.info(
                    "Job %s: Spotify track %r -> candidate %d/%d %s",
                    job_id,
                    search_query,
                    attempt,
                    len(candidate_urls),
                    source_url,
                )
                try:
                    # Extraction uses a public proxy fallback when YouTube bot-checks this IP;
                    # the media itself is then downloaded directly from this server.
                    source_info = extract_youtube_info(source_url, settings)
                    info = (
                        download_youtube_info(
                            source_info,
                            job_id=job_id,
                            workdir=workdir,
                            format_id="mp3",
                            settings=settings,
                            progress_hooks=[reporter.on_progress],
                            postprocessor_hooks=[reporter.on_postprocessor],
                            audio_bitrate_kbps=SPOTIFY_AUDIO_BITRATE_KBPS,
                        )
                        or source_info
                    )
                    last_error = None
                    break
                except APIError as exc:
                    last_error = exc
                    if attempt < len(candidate_urls) and exc.code != "upstream_rate_limited":
                        logger.warning(
                            "Job %s: Spotify candidate %s failed (%s); trying next match",
                            job_id,
                            source_url,
                            exc.code,
                        )
                        continue
                    raise
            if last_error is not None:
                raise last_error
            reporter.check_cancelled(force=True)

            kind = "audio"
            output = find_output_file(workdir, job_id, kind)
            artists = [artist.strip() for artist in artists_text.split(",") if artist.strip()]
            tag_mp3_file(
                output,
                title=track_title,
                artists=artists,
                year=str(job.get("year") or "").strip() or None,
                thumbnail_url=str(job.get("thumbnail") or "").strip() or None,
                settings=settings,
            )
            title = track_title
            filename = build_download_filename(
                f"{artists_text} - {track_title}" if artists_text else track_title, kind
            )
            thumbnail = str(job.get("thumbnail") or "").strip() or info.get("thumbnail")
            duration_value = float(job.get("duration") or 0)
        else:
            format_id = str(job.get("format_id") or "mp4-720")
            logger.info("Job %s: downloading %s (%s)", job_id, job.get("url"), format_id)
            if platform == "youtube":
                source_info = extract_youtube_info(str(job["url"]), settings)
                info = (
                    download_youtube_info(
                        source_info,
                        job_id=job_id,
                        workdir=workdir,
                        format_id=format_id,
                        settings=settings,
                        progress_hooks=[reporter.on_progress],
                        postprocessor_hooks=[reporter.on_postprocessor],
                    )
                    or source_info
                )
            else:
                options = build_download_options(
                    job_id=job_id,
                    workdir=workdir,
                    format_id=format_id,
                    settings=settings,
                    progress_hooks=[reporter.on_progress],
                    postprocessor_hooks=[reporter.on_postprocessor],
                )
                with yt_dlp.YoutubeDL(options) as ydl:
                    info = ydl.extract_info(str(job["url"]), download=True)

            reporter.check_cancelled(force=True)

            if info and info.get("_type") in ("playlist", "multi_video"):
                entries = [entry for entry in (info.get("entries") or []) if entry]
                info = entries[0] if entries else info
            info = info or {}

            # /info rejects these up front, but /download can be called directly.
            if info.get("is_live"):
                raise APIError("unsupported_url", "Live streams are not supported.", 422)
            duration_value = float(info.get("duration") or 0)
            if duration_value > settings.max_duration_seconds:
                raise APIError(
                    "video_too_long",
                    f"This video is longer than the {settings.max_duration_seconds // 60} minute limit.",
                    422,
                )

            output = find_output_file(workdir, job_id, kind)
            title = str(info.get("title") or "Untitled video").strip()
            filename = build_download_filename(title, kind)
            thumbnail = info.get("thumbnail")

        final_path = settings.downloads_dir / output.name
        os.replace(output, final_path)

        filesize = final_path.stat().st_size
        now = time.time()

        store.update_job(
            job_id,
            ttl=settings.file_ttl_seconds,
            status="completed",
            progress=100,
            stage="Ready",
            file_path=str(final_path),
            filename=filename,
            filesize=filesize,
            mime_type=MIME_TYPES.get(kind, "application/octet-stream"),
            title=title,
            thumbnail=thumbnail,
            duration=duration_value,
            completed_at=now,
            expires_at=now + settings.file_ttl_seconds,
            updated_at=now,
        )
        logger.info("Job %s completed: %s (%d bytes)", job_id, filename, filesize)
    except DownloadCancelled:
        logger.info("Job %s was cancelled", job_id)
        try:
            store.update_job(job_id, status="cancelled", stage="Cancelled", updated_at=time.time(), ttl=300)
        except Exception:  # noqa: BLE001
            logger.warning("Could not mark job %s as cancelled", job_id, exc_info=True)
    except DownloadError as exc:
        _fail_job(store, job_id, translate_ytdlp_error(str(exc)))
    except APIError as exc:
        _fail_job(store, job_id, exc)
    except Exception:  # noqa: BLE001 - a job must never crash the worker process
        logger.exception("Job %s failed unexpectedly", job_id)
        _fail_job(store, job_id, APIError("download_failed", "The download failed unexpectedly. Please try again.", 500))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


@celery_app.task(name="app.tasks.cleanup_expired_files")
def cleanup_expired_files() -> dict[str, int]:
    """Periodic sweep that deletes finished files and temp dirs older than the TTL."""
    settings = get_settings()
    store = get_store()
    now = time.time()
    removed_files = 0
    removed_tmp = 0

    if settings.downloads_dir.exists():
        for path in settings.downloads_dir.iterdir():
            try:
                if not path.is_file():
                    continue
                if now - path.stat().st_mtime < settings.file_ttl_seconds:
                    continue
                job_id = path.stem
                path.unlink(missing_ok=True)
                if store.get_job(job_id):
                    store.delete_job(job_id)
                removed_files += 1
            except OSError:
                logger.warning("Could not delete expired download %s", path, exc_info=True)

    if settings.tmp_dir.exists():
        for entry in settings.tmp_dir.iterdir():
            try:
                if now - entry.stat().st_mtime < settings.file_ttl_seconds:
                    continue
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
                removed_tmp += 1
            except OSError:
                logger.warning("Could not delete temp entry %s", entry, exc_info=True)

    if removed_files or removed_tmp:
        logger.info("Cleanup removed %d expired file(s) and %d temp entr(ies)", removed_files, removed_tmp)
    return {"files": removed_files, "tmp": removed_tmp}


@worker_ready.connect
def _log_worker_runtime(**_kwargs: Any) -> None:
    ffmpeg = shutil.which("ffmpeg") or "MISSING"
    proxy_enabled = "yes" if get_settings().ytdlp_proxy else "no"
    runtimes = ", ".join(sorted(available_js_runtimes())) or "NONE (YouTube may return HTTP 403)"
    logger.info(
        "VidGrab worker ready | yt-dlp %s | ffmpeg %s | js-runtimes %s | proxy %s",
        yt_dlp.version.__version__,
        ffmpeg,
        runtimes,
        proxy_enabled,
    )
