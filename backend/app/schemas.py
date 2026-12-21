from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class InfoRequest(BaseModel):
    url: str = Field(min_length=1, max_length=4096, examples=["https://www.youtube.com/watch?v=dQw4w9WgXcQ"])


class DownloadRequest(BaseModel):
    url: str = Field(min_length=1, max_length=4096)
    format_id: str = Field(default="mp4-720", examples=["mp4-720"])

    @field_validator("format_id")
    @classmethod
    def _strip_format(cls, value: str) -> str:
        return value.strip().lower()


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class FormatOption(BaseModel):
    id: str
    kind: Literal["video", "audio"]
    label: str
    ext: str
    quality: str
    height: int | None = None
    actual_height: int | None = None
    bitrate: int | None = None
    estimated_size: int | None = None
    available: bool = True
    note: str | None = None


class MediaInfoResponse(BaseModel):
    url: str
    platform: Literal["youtube", "facebook", "tiktok", "spotify"]
    id: str
    title: str
    thumbnail: str | None = None
    duration: int = 0
    uploader: str | None = None
    view_count: int | None = None
    formats: list[FormatOption]


class DownloadAccepted(BaseModel):
    job_id: str
    status: str


class JobStatusResponse(BaseModel):
    job_id: str
    status: Literal["queued", "downloading", "processing", "completed", "failed", "cancelled", "expired"]
    progress: int
    stage: str
    format_id: str
    kind: str | None = None
    title: str | None = None
    filename: str | None = None
    filesize: int | None = None
    mime_type: str | None = None
    error: ErrorDetail | None = None
    created_at: float | None = None
    completed_at: float | None = None
    expires_at: float | None = None
    download_url: str | None = None


class CancelResponse(BaseModel):
    job_id: str
    status: str


class HealthResponse(BaseModel):
    status: str
    redis: bool
    ffmpeg: bool
    yt_dlp: str
    version: str


def public_job_status(job: dict[str, Any], file_exists: bool) -> dict[str, Any]:
    """Shape an internal job record for GET /status/{job_id}."""
    status = job.get("status", "queued")
    if status == "completed" and not file_exists:
        status = "expired"

    error = job.get("error")
    if isinstance(error, dict):
        error_payload = {"code": str(error.get("code") or "download_failed"), "message": str(error.get("message") or "Download failed.")}
    else:
        error_payload = None

    stage = job.get("stage") or "Queued"
    if status == "expired":
        stage = "File expired"
        error_payload = {
            "code": "file_expired",
            "message": "This file expired on the server. Please download it again.",
        }

    download_url = f"/file/{job['id']}" if status == "completed" else None

    return {
        "job_id": job["id"],
        "status": status,
        "progress": int(max(0, min(100, int(job.get("progress") or 0)))),
        "stage": stage,
        "format_id": job.get("format_id") or "mp4-720",
        "kind": job.get("kind"),
        "title": job.get("title"),
        "filename": job.get("filename"),
        "filesize": job.get("filesize"),
        "mime_type": job.get("mime_type"),
        "error": error_payload,
        "created_at": job.get("created_at"),
        "completed_at": job.get("completed_at"),
        "expires_at": job.get("expires_at"),
        "download_url": download_url,
    }
