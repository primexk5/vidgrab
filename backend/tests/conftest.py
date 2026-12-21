from __future__ import annotations

import fakeredis
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.ratelimit import RateLimiter
from app.storage import JobStore


@pytest.fixture()
def store(tmp_path, monkeypatch) -> JobStore:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    get_settings.cache_clear()
    settings = get_settings()
    settings.ensure_dirs()
    client = fakeredis.FakeRedis(decode_responses=True)
    job_store = JobStore(client, settings.job_ttl_seconds, settings.file_ttl_seconds)
    app.state.store = job_store
    app.state.rate_limiter = RateLimiter(job_store, settings.rate_limit_window_seconds)
    yield job_store
    get_settings.cache_clear()


@pytest.fixture()
def client(store: JobStore) -> TestClient:
    # No context manager: skip lifespan so the injected fake Redis store is used.
    return TestClient(app, raise_server_exceptions=False)
