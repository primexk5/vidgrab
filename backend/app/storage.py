"""Redis-backed job storage.

Each job is a Redis hash at ``job:{job_id}`` with a TTL. Hash fields are updated
individually (HSET) so worker progress updates can never overwrite a
cancellation written by the API.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import redis

logger = logging.getLogger(__name__)

JOB_KEY = "job:{job_id}"
CANCEL_KEY = "job:{job_id}:cancel"

ACTIVE_STATUSES = ("queued", "downloading", "processing")
TERMINAL_STATUSES = ("completed", "failed", "cancelled", "expired")


def job_key(job_id: str) -> str:
    return JOB_KEY.format(job_id=job_id)


def cancel_key(job_id: str) -> str:
    return CANCEL_KEY.format(job_id=job_id)


def create_redis_client(redis_url: str) -> redis.Redis:
    return redis.Redis.from_url(
        redis_url,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=5,
        health_check_interval=30,
    )


def _encode(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"))
    return str(value)


class JobStore:
    def __init__(self, client: redis.Redis, job_ttl_seconds: int, file_ttl_seconds: int) -> None:
        self.redis = client
        self.job_ttl_seconds = job_ttl_seconds
        self.file_ttl_seconds = file_ttl_seconds

    def ping(self) -> bool:
        try:
            return bool(self.redis.ping())
        except redis.RedisError:
            logger.warning("Redis ping failed", exc_info=True)
            return False

    def create_job(self, job_id: str, record: dict[str, Any]) -> None:
        mapping = {key: _encode(value) for key, value in record.items() if value is not None}
        pipe = self.redis.pipeline()
        pipe.hset(job_key(job_id), mapping=mapping)
        pipe.expire(job_key(job_id), self.job_ttl_seconds)
        pipe.execute()

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        raw = self.redis.hgetall(job_key(job_id))
        if not raw:
            return None
        return self._decode(raw)

    def update_job(self, job_id: str, ttl: int | None = None, **fields: Any) -> None:
        mapping = {key: _encode(value) for key, value in fields.items() if value is not None}
        if not mapping:
            return
        pipe = self.redis.pipeline()
        pipe.hset(job_key(job_id), mapping=mapping)
        # Progress updates keep long-running jobs alive; terminal updates pass an explicit TTL.
        pipe.expire(job_key(job_id), ttl if ttl is not None else self.job_ttl_seconds)
        pipe.execute()

    def expire_job(self, job_id: str, ttl: int) -> None:
        self.redis.expire(job_key(job_id), ttl)

    def delete_job(self, job_id: str) -> None:
        self.redis.delete(job_key(job_id), cancel_key(job_id))

    def set_cancel_flag(self, job_id: str, ttl: int = 7200) -> None:
        self.redis.set(cancel_key(job_id), "1", ex=ttl)

    def is_cancelled(self, job_id: str) -> bool:
        if self.redis.exists(cancel_key(job_id)):
            return True
        status = self.redis.hget(job_key(job_id), "status")
        return status == "cancelled"

    @staticmethod
    def _decode(raw: dict[str, str]) -> dict[str, Any]:
        job: dict[str, Any] = dict(raw)

        for key in ("progress", "filesize"):
            if key in job and job[key] != "":
                try:
                    job[key] = int(float(job[key]))
                except (TypeError, ValueError):
                    job[key] = 0 if key == "progress" else None

        for key in ("duration", "created_at", "updated_at", "started_at", "completed_at", "expires_at"):
            if key in job and job[key] != "":
                try:
                    job[key] = float(job[key])
                except (TypeError, ValueError):
                    job[key] = None

        error = job.get("error")
        if error:
            try:
                job["error"] = json.loads(error)
            except (TypeError, ValueError):
                job["error"] = {"code": "download_failed", "message": str(error)}
        else:
            job["error"] = None

        if job.get("progress") is None:
            job["progress"] = 0
        return job
