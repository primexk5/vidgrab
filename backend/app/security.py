"""URL allow-listing and platform detection.

Only public YouTube, Facebook and TikTok links are accepted. Hosts are matched
against an exact allow-list (no suffix matching), credentials and non-standard
ports are rejected, and fragments are stripped before the URL reaches yt-dlp.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse, urlunparse

from .errors import APIError

SUPPORTED_HOSTS: dict[str, str] = {
    # YouTube
    "youtube.com": "youtube",
    "www.youtube.com": "youtube",
    "m.youtube.com": "youtube",
    "music.youtube.com": "youtube",
    "youtu.be": "youtube",
    "youtube-nocookie.com": "youtube",
    "www.youtube-nocookie.com": "youtube",
    # Facebook
    "facebook.com": "facebook",
    "www.facebook.com": "facebook",
    "m.facebook.com": "facebook",
    "web.facebook.com": "facebook",
    "mbasic.facebook.com": "facebook",
    "fb.watch": "facebook",
    "www.fb.watch": "facebook",
    "fb.com": "facebook",
    "www.fb.com": "facebook",
    # TikTok
    "tiktok.com": "tiktok",
    "www.tiktok.com": "tiktok",
    "m.tiktok.com": "tiktok",
    "vm.tiktok.com": "tiktok",
    "vt.tiktok.com": "tiktok",
    "v.tiktok.com": "tiktok",
    # Spotify (single tracks only; spotify.link short links are resolved server-side)
    "open.spotify.com": "spotify",
    "play.spotify.com": "spotify",
    "spotify.link": "spotify",
    "www.spotify.link": "spotify",
}

MAX_URL_LENGTH = 2048
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def validate_media_url(raw: str) -> str:
    """Validate and normalize a user supplied media URL."""
    if not isinstance(raw, str):
        raise APIError("invalid_url", "The link must be a string.", 422)

    url = raw.strip()
    if not url:
        raise APIError("invalid_url", "Paste a YouTube, Facebook or TikTok link first.", 422)
    if len(url) > MAX_URL_LENGTH:
        raise APIError("invalid_url", "That link is too long.", 422)
    if CONTROL_CHARS.search(url) or any(ch.isspace() for ch in url):
        raise APIError("invalid_url", "The link contains invalid characters.", 422)

    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError as exc:
        raise APIError("invalid_url", "That does not look like a valid link.", 422) from exc

    if parsed.scheme.lower() not in ("http", "https"):
        raise APIError("invalid_url", "Only http and https links are supported.", 422)
    if parsed.username or parsed.password:
        raise APIError("invalid_url", "Links containing login credentials are not allowed.", 422)
    if port not in (None, 80, 443):
        raise APIError("invalid_url", "Links with custom ports are not allowed.", 422)

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or host not in SUPPORTED_HOSTS:
        raise APIError(
            "unsupported_platform",
            "Unsupported link. Only YouTube, Facebook, TikTok and Spotify URLs are allowed.",
            422,
        )

    normalized = parsed._replace(
        scheme="https",
        netloc=host if port in (None, 80, 443) else f"{host}:{port}",
        fragment="",
    )
    # Drop default ports entirely; keep the original path and query.
    if port in (None, 80, 443):
        normalized = normalized._replace(netloc=host)
    return urlunparse(normalized)


def detect_platform(url: str) -> str:
    """Return 'youtube', 'facebook', 'tiktok' or 'spotify' for an already validated URL."""
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    platform = SUPPORTED_HOSTS.get(host)
    if platform is None:
        raise APIError(
            "unsupported_platform",
            "Unsupported link. Only YouTube, Facebook, TikTok and Spotify URLs are allowed.",
            422,
        )
    return platform
