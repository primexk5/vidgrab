from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "VidGrab API"
    redis_url: str = "redis://localhost:6379/0"
    data_dir: Path = Path("./data")

    # Files are removed from the server this many seconds after they finish.
    file_ttl_seconds: int = 3600
    # How long a job record (queued/downloading/failed) lives in Redis.
    job_ttl_seconds: int = 3600

    # Rate limiting (fixed window, per client IP).
    rate_limit_window_seconds: int = 60
    default_rate_limit: int = 180
    info_rate_limit: int = 30
    download_rate_limit: int = 15
    status_rate_limit: int = 300
    file_rate_limit: int = 60

    # Set to true only when the API sits behind a trusted reverse proxy that
    # overwrites X-Forwarded-For (otherwise clients could spoof their IP).
    trust_proxy_headers: bool = False
    cors_origins: str = "*"

    # Optional outbound proxy for yt-dlp, e.g. http://user:pass@host:8080 or socks5://host:1080.
    ytdlp_proxy: str | None = None
    # Optional Netscape-format cookies file for videos that need a logged-in session.
    ytdlp_cookies_file: str | None = None
    ytdlp_socket_timeout: int = 30
    # Force IPv4 for yt-dlp/ffmpeg network access. Prevents long hangs on hosts
    # with broken IPv6 routing; set YTDLP_FORCE_IPV4=false on IPv6-only servers.
    ytdlp_force_ipv4: bool = True
    # When YouTube bot-checks this server's IP, route only the small extraction
    # request through a discovered free public proxy (media download stays direct).
    ytdlp_public_proxies: bool = True
    # Run download jobs as threads inside the API process instead of Celery
    # (used by start-all.sh on memory-limited single-container hosts like Render).
    inline_jobs: bool = False
    max_duration_seconds: int = 4 * 60 * 60

    @field_validator("ytdlp_proxy", "ytdlp_cookies_file", mode="before")
    @classmethod
    def _blank_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("file_ttl_seconds", "job_ttl_seconds", "rate_limit_window_seconds")
    @classmethod
    def _must_be_positive(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("must be greater than zero")
        return value

    @property
    def downloads_dir(self) -> Path:
        return self.data_dir / "downloads"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
        return origins or ["*"]

    def ensure_dirs(self) -> None:
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
