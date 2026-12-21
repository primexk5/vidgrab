from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
import app.tasks as tasks_module
from app.config import get_settings
from app.errors import APIError
from app.storage import JobStore

MEDIA_INFO = {
    "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "platform": "youtube",
    "id": "dQw4w9WgXcQ",
    "title": "Test video",
    "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
    "duration": 212,
    "uploader": "Tester",
    "view_count": 1234,
    "formats": [
        {
            "id": "mp4-720",
            "kind": "video",
            "label": "720p",
            "ext": "mp4",
            "quality": "720p",
            "height": 720,
            "actual_height": 720,
            "bitrate": None,
            "estimated_size": 10_000_000,
            "available": True,
            "note": None,
        },
        {
            "id": "mp3",
            "kind": "audio",
            "label": "MP3",
            "ext": "mp3",
            "quality": "192 kbps",
            "height": None,
            "actual_height": None,
            "bitrate": 192,
            "estimated_size": 5_000_000,
            "available": True,
            "note": None,
        },
    ],
}


def _create_completed_job(store: JobStore, job_id: str, content: bytes = b"0123456789", filename: str = "video.mp4") -> Path:
    settings = get_settings()
    path = settings.downloads_dir / f"{job_id}.mp4"
    path.write_bytes(content)
    store.create_job(
        job_id,
        {
            "id": job_id,
            "url": MEDIA_INFO["url"],
            "platform": "youtube",
            "format_id": "mp4-720",
            "kind": "video",
            "status": "completed",
            "progress": 100,
            "stage": "Ready",
            "file_path": str(path),
            "filename": filename,
            "filesize": len(content),
            "mime_type": "video/mp4",
            "title": "Test video",
            "created_at": time.time(),
            "completed_at": time.time(),
            "expires_at": time.time() + 3600,
        },
    )
    return path


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["redis"] is True
    assert body["status"] in ("ok", "degraded")
    assert "yt_dlp" in body


def test_info_success(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, str] = {}

    def fake_info(url: str, settings=None):
        seen["url"] = url
        return MEDIA_INFO

    monkeypatch.setattr(main_module, "get_media_info", fake_info)
    response = client.post("/info", json={"url": "http://youtu.be/dQw4w9WgXcQ?t=3#frag"})
    assert response.status_code == 200
    assert response.json()["title"] == "Test video"
    assert response.json()["platform"] == "youtube"
    assert seen["url"] == "https://youtu.be/dQw4w9WgXcQ?t=3"


def test_info_unsupported_platform(client: TestClient) -> None:
    response = client.post("/info", json={"url": "https://vimeo.com/123"})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "unsupported_platform"
    assert "YouTube" in body["error"]["message"]


def test_info_private_video_error(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_info(url: str, settings=None):
        raise APIError("private_or_restricted", "This video is private.", 422)

    monkeypatch.setattr(main_module, "get_media_info", fake_info)
    response = client.post("/info", json={"url": "https://www.tiktok.com/@a/video/1"})
    assert response.status_code == 422
    assert response.json() == {"error": {"code": "private_or_restricted", "message": "This video is private."}}


def test_info_validation_error_shape(client: TestClient) -> None:
    response = client.post("/info", json={})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_rate_limit_per_ip(client: TestClient, store: JobStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INFO_RATE_LIMIT", "2")
    get_settings.cache_clear()
    monkeypatch.setattr(main_module, "get_media_info", lambda url, settings=None: MEDIA_INFO)

    assert client.post("/info", json={"url": "https://youtu.be/abc"}).status_code == 200
    assert client.post("/info", json={"url": "https://youtu.be/abc"}).status_code == 200
    blocked = client.post("/info", json={"url": "https://youtu.be/abc"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert "Retry-After" in blocked.headers

    # X-Forwarded-For is ignored unless TRUST_PROXY_HEADERS is enabled.
    spoofed = client.post(
        "/info",
        json={"url": "https://youtu.be/abc"},
        headers={"X-Forwarded-For": "203.0.113.9"},
    )
    assert spoofed.status_code == 429

    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    get_settings.cache_clear()
    trusted = client.post(
        "/info",
        json={"url": "https://youtu.be/abc"},
        headers={"X-Forwarded-For": "203.0.113.9, 10.0.0.1"},
    )
    assert trusted.status_code == 200


def test_download_job_lifecycle(client: TestClient, store: JobStore, monkeypatch: pytest.MonkeyPatch) -> None:
    enqueued: list[list[str]] = []

    def fake_apply_async(args=None, task_id=None, **kwargs):
        enqueued.append(list(args or []))

    monkeypatch.setattr(main_module.process_download, "apply_async", fake_apply_async)

    response = client.post("/download", json={"url": "https://www.youtube.com/watch?v=abc", "format_id": "MP4-720"})
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    assert enqueued == [[job_id]]

    status = client.get(f"/status/{job_id}")
    assert status.status_code == 200
    body = status.json()
    assert body["status"] == "queued"
    assert body["download_url"] is None
    assert body["format_id"] == "mp4-720"

    not_ready = client.get(f"/file/{job_id}")
    assert not_ready.status_code == 409
    assert not_ready.json()["error"]["code"] == "job_not_ready"

    store.update_job(job_id, status="downloading", progress=40, stage="Downloading from youtube")
    body = client.get(f"/status/{job_id}").json()
    assert body["status"] == "downloading"
    assert body["progress"] == 40

    cancelled = client.delete(f"/download/{job_id}")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert store.is_cancelled(job_id) is True
    assert client.get(f"/status/{job_id}").json()["status"] == "cancelled"


def test_download_rejects_bad_input(client: TestClient, store: JobStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main_module.process_download, "apply_async", lambda **kwargs: None)
    assert client.post("/download", json={"url": "https://example.com/x", "format_id": "mp4-720"}).status_code == 422
    bad_format = client.post("/download", json={"url": "https://youtu.be/abc", "format_id": "mkv-4k"})
    assert bad_format.status_code == 422
    assert bad_format.json()["error"]["code"] == "invalid_format"


def test_download_queue_unavailable(client: TestClient, store: JobStore, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_apply_async(**kwargs):
        raise ConnectionError("redis down")

    monkeypatch.setattr(main_module.process_download, "apply_async", broken_apply_async)
    response = client.post("/download", json={"url": "https://youtu.be/abc", "format_id": "mp3"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "queue_unavailable"


def test_file_streaming_and_ranges(client: TestClient, store: JobStore) -> None:
    job_id = "a" * 32
    path = _create_completed_job(store, job_id, b"0123456789", "My Video.mp4")

    status = client.get(f"/status/{job_id}").json()
    assert status["status"] == "completed"
    assert status["progress"] == 100
    assert status["download_url"] == f"/file/{job_id}"
    assert status["filename"] == "My Video.mp4"

    full = client.get(f"/file/{job_id}")
    assert full.status_code == 200
    assert full.content == b"0123456789"
    assert full.headers["content-type"] == "video/mp4"
    assert full.headers["accept-ranges"] == "bytes"
    assert "My Video.mp4" in full.headers["content-disposition"]

    partial = client.get(f"/file/{job_id}", headers={"Range": "bytes=2-5"})
    assert partial.status_code == 206
    assert partial.content == b"2345"
    assert partial.headers["content-range"] == "bytes 2-5/10"
    assert partial.headers["content-length"] == "4"

    suffix = client.get(f"/file/{job_id}", headers={"Range": "bytes=-3"})
    assert suffix.status_code == 206
    assert suffix.content == b"789"

    invalid = client.get(f"/file/{job_id}", headers={"Range": "bytes=50-60"})
    assert invalid.status_code == 416
    assert invalid.headers["content-range"] == "bytes */10"

    # Completed job whose file was deleted reports expired.
    path.unlink()
    expired = client.get(f"/status/{job_id}").json()
    assert expired["status"] == "expired"
    assert expired["error"]["code"] == "file_expired"
    assert client.get(f"/file/{job_id}").status_code == 404


def test_file_unknown_and_invalid_ids(client: TestClient, store: JobStore) -> None:
    assert client.get("/status/not-a-job").status_code == 404
    assert client.get(f"/status/{'b' * 32}").status_code == 404
    assert client.get(f"/file/{'c' * 32}").status_code == 404


def test_delete_completed_job_removes_file(client: TestClient, store: JobStore) -> None:
    job_id = "d" * 32
    path = _create_completed_job(store, job_id)
    response = client.delete(f"/download/{job_id}")
    assert response.status_code == 200
    assert not path.exists()
    assert store.get_job(job_id) is None


def test_failed_job_status(client: TestClient, store: JobStore) -> None:
    job_id = "e" * 32
    store.create_job(
        job_id,
        {
            "id": job_id,
            "url": "https://youtu.be/abc",
            "platform": "youtube",
            "format_id": "mp3",
            "kind": "audio",
            "status": "failed",
            "progress": 1,
            "stage": "Failed",
            "error": {"code": "video_unavailable", "message": "This video was removed."},
            "created_at": time.time(),
        },
    )
    body = client.get(f"/status/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"] == {"code": "video_unavailable", "message": "This video was removed."}
    assert body["download_url"] is None


def test_cleanup_expired_files(store: JobStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tasks_module, "_store", store)
    settings = get_settings()
    fresh_id = "1" * 32
    old_id = "2" * 32
    fresh_file = _create_completed_job(store, fresh_id)
    old_file = _create_completed_job(store, old_id)
    old_time = time.time() - settings.file_ttl_seconds - 10
    os.utime(old_file, (old_time, old_time))

    stale_tmp = settings.tmp_dir / "old-job"
    stale_tmp.mkdir(parents=True)
    (stale_tmp / "part.bin").write_bytes(b"x")
    os.utime(stale_tmp, (old_time, old_time))

    result = tasks_module.cleanup_expired_files()
    assert result == {"files": 1, "tmp": 1}
    assert fresh_file.exists()
    assert not old_file.exists()
    assert store.get_job(old_id) is None
    assert store.get_job(fresh_id) is not None
    assert not stale_tmp.exists()


# --------------------------------------------------------------------------- #
# Spotify
# --------------------------------------------------------------------------- #
SPOTIFY_INFO = {
    "url": "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT",
    "platform": "spotify",
    "id": "4cOdK2wGLETKBW3PvgPWqT",
    "title": "Never Gonna Give You Up",
    "thumbnail": "https://i.scdn.co/image/cover",
    "duration": 213,
    "uploader": "Rick Astley",
    "view_count": None,
    "formats": [
        {
            "id": "mp4-720",
            "kind": "video",
            "label": "720p",
            "ext": "mp4",
            "quality": "720p",
            "height": 720,
            "actual_height": None,
            "bitrate": None,
            "estimated_size": None,
            "available": False,
            "note": "Spotify tracks are audio only.",
        },
        {
            "id": "mp3",
            "kind": "audio",
            "label": "MP3",
            "ext": "mp3",
            "quality": "320 kbps",
            "height": None,
            "actual_height": None,
            "bitrate": 320,
            "estimated_size": 8_520_000,
            "available": True,
            "note": None,
        },
    ],
}

SPOTIFY_TRACK = {
    "id": "4cOdK2wGLETKBW3PvgPWqT",
    "url": "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT",
    "title": "Never Gonna Give You Up",
    "artists": ["Rick Astley"],
    "duration": 213,
    "thumbnail": "https://i.scdn.co/image/cover",
    "year": "1987",
    "search_query": "Rick Astley - Never Gonna Give You Up audio",
}


def test_spotify_info(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main_module, "get_media_info", lambda url, settings=None: SPOTIFY_INFO)
    response = client.post("/info", json={"url": "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT?si=abc"})
    assert response.status_code == 200
    body = response.json()
    assert body["platform"] == "spotify"
    assert body["formats"][-1]["id"] == "mp3"
    assert body["formats"][-1]["bitrate"] == 320


def test_spotify_download_creates_enriched_job(client: TestClient, store: JobStore, monkeypatch: pytest.MonkeyPatch) -> None:
    enqueued: list[list[str]] = []
    monkeypatch.setattr(main_module, "fetch_spotify_track", lambda url, settings=None: SPOTIFY_TRACK)
    monkeypatch.setattr(main_module.process_download, "apply_async", lambda args=None, task_id=None, **kw: enqueued.append(list(args or [])))

    response = client.post(
        "/download",
        json={"url": "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", "format_id": "mp3"},
    )
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    assert enqueued == [[job_id]]

    job = store.get_job(job_id)
    assert job is not None
    assert job["platform"] == "spotify"
    assert job["kind"] == "audio"
    assert job["format_id"] == "mp3"
    assert job["title"] == "Never Gonna Give You Up"
    assert job["artists"] == "Rick Astley"
    assert job["search_query"] == "Rick Astley - Never Gonna Give You Up audio"
    assert job["quality"] == "320kbps"
    assert job["duration"] == 213.0

    status = client.get(f"/status/{job_id}").json()
    assert status["status"] == "queued"
    assert status["kind"] == "audio"


def test_spotify_rejects_video_formats(client: TestClient, store: JobStore, monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"fetch": False}

    def fake_fetch(url, settings=None):
        called["fetch"] = True
        return SPOTIFY_TRACK

    monkeypatch.setattr(main_module, "fetch_spotify_track", fake_fetch)
    response = client.post(
        "/download",
        json={"url": "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", "format_id": "mp4-720"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_format"
    assert called["fetch"] is False


def test_health_accepts_head(client: TestClient) -> None:
    # Render's port/health probes may use HEAD requests.
    response = client.head("/health")
    assert response.status_code == 200
