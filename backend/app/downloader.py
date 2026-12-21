"""yt-dlp integration: metadata lookup, format selection and download options."""

from __future__ import annotations

import json
import logging
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin, urlparse

import httpx
import yt_dlp
from yt_dlp.utils import DownloadError

from . import proxy_pool
from .config import Settings, get_settings
from .errors import APIError
from .security import detect_platform

logger = logging.getLogger(__name__)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
INVALID_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]+')

VIDEO_TARGETS = (1080, 720, 360)
AUDIO_BITRATE_KBPS = 192
SPOTIFY_AUDIO_BITRATE_KBPS = 320
SPOTIFY_TRACK_HOSTS = ("open.spotify.com", "play.spotify.com")
SPOTIFY_SHORT_HOSTS = ("spotify.link", "www.spotify.link")
SPOTIFY_TRACK_ID_RE = re.compile(r"^[A-Za-z0-9]{22}$")
SPOTIFY_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S)
SPOTIFY_UNSUPPORTED_SEGMENTS = {"album", "playlist", "artist", "show", "episode", "user"}
SPOTIFY_MATCH_LIMIT = 5
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

# format_id -> (kind, height cap)
FORMAT_TABLE: dict[str, tuple[str, int | None]] = {
    "mp4-1080": ("video", 1080),
    "mp4-720": ("video", 720),
    "mp4-360": ("video", 360),
    "mp3": ("audio", None),
}
MIME_TYPES = {"video": "video/mp4", "audio": "audio/mpeg"}
EXTENSIONS = {"video": "mp4", "audio": "mp3"}


def parse_format_id(format_id: str) -> tuple[str, int | None]:
    if format_id not in FORMAT_TABLE:
        raise APIError(
            "invalid_format",
            "Unsupported format. Choose MP4 (360p, 720p, 1080p) or MP3.",
            422,
        )
    return FORMAT_TABLE[format_id]


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text or "").strip()


def translate_ytdlp_error(raw_message: str, *, log_warning: bool = True) -> APIError:
    """Map noisy yt-dlp errors onto stable API errors the app can present."""
    message = strip_ansi(raw_message)
    lowered = message.lower()
    if log_warning:
        logger.warning("yt-dlp error: %s", message[:500])

    # YouTube shows this to datacenter/cloud IPs (Render, Fly, VPS, ...). It must be
    # checked before the generic "sign in" rule below.
    if any(token in lowered for token in ("not a bot", "bot check", "unusual traffic", "confirm you’re not a bot")):
        return APIError(
            "upstream_bot_check",
            "YouTube is blocking the server's IP with a bot check. Add a proxy (YTDLP_PROXY) or a cookies file "
            "(YTDLP_COOKIES_FILE) to the backend and try again.",
            502,
        )

    if any(
        token in lowered
        for token in (
            "http error 403",
            "403: forbidden",
            "unable to download video data",
            "forbidden",
        )
    ):
        return APIError(
            "upstream_forbidden",
            "The platform refused to serve this media (HTTP 403). It may be region-locked or restricted, "
            "or the server's IP is blocked. Please try again later.",
            502,
        )

    if any(
        token in lowered
        for token in (
            "private video",
            "this video is private",
            "login required",
            "sign in",
            "requires authentication",
            "use --cookies",
            "cookies-from-browser",
            "members-only",
            "join this channel",
            "confirm your age",
            "age-restricted",
            "this content is only available to",
            "logged-in",
            "login",
        )
    ):
        return APIError(
            "private_or_restricted",
            "This video is private, age-restricted or requires login. Only public videos can be downloaded.",
            422,
        )

    if any(
        token in lowered
        for token in (
            "not available in your country",
            "geo restrict",
            "blocked it in your country",
            "available from your location",
        )
    ):
        return APIError(
            "video_unavailable",
            "This video is not available in the server's region.",
            422,
        )

    if any(
        token in lowered
        for token in (
            "video unavailable",
            "has been removed",
            "no longer available",
            "does not exist",
            "not found",
            "404",
            "deleted",
            "account has been",
            "content isn't available",
            "this post is unavailable",
            "this content isn't available",
            "video has been",
            "unable to find",
        )
    ):
        return APIError(
            "video_unavailable",
            "This video was removed or is unavailable.",
            422,
        )

    if any(token in lowered for token in ("too many requests", "rate-limit", "rate limit", "http error 429", "429")):
        return APIError(
            "upstream_rate_limited",
            "The platform is temporarily limiting requests. Please try again in a few minutes.",
            429,
        )

    if any(
        token in lowered
        for token in (
            "unsupported url",
            "is not a valid url",
            "no video formats found",
            "no video could be found",
            "unable to extract",
            "no suitable",
            "requested format is not available",
            "there is no video",
        )
    ):
        return APIError(
            "unsupported_url",
            "This link is not supported or does not contain a downloadable video.",
            422,
        )

    if any(
        token in lowered
        for token in (
            "timed out",
            "timeout",
            "connection",
            "unable to download webpage",
            "failed to resolve",
            "network is unreachable",
            "temporary failure",
            "http error 5",
            "remote end closed",
            "eof occurred",
        )
    ):
        return APIError(
            "upstream_unreachable",
            "Could not reach the platform. Please try again in a moment.",
            502,
        )

    return APIError(
        "download_failed",
        "The platform rejected the request. The link may be invalid or the video may be restricted.",
        422,
    )


def available_js_runtimes() -> dict[str, dict[str, Any]]:
    """JavaScript runtimes yt-dlp can use to solve YouTube's JS challenges.

    yt-dlp enables only Deno by default; Node.js >= 22, Bun and QuickJS also work
    when they are installed. Without one, some YouTube media URLs return HTTP 403.
    """
    runtimes: dict[str, dict[str, Any]] = {}
    for name in ("deno", "node", "bun", "quickjs"):
        path = shutil.which(name)
        if path:
            runtimes[name] = {"path": path}
    return runtimes


# Ordered fallbacks for YouTube extraction. yt-dlp's default clients (tv_samsung,
# visionos) frequently trigger "Sign in to confirm you're not a bot" on cloud
# IPs like Render/Fly/VPS, while these clients often still work.
YOUTUBE_CLIENT_ATTEMPTS: tuple[tuple[str, ...] | None, ...] = (
    None,
    ("android_vr",),
    ("web_embedded",),
    ("ios", "web_safari", "mweb", "tv_simply"),
)
RETRYABLE_YOUTUBE_CODES = {
    "upstream_bot_check",
    "upstream_forbidden",
    "unsupported_url",
    "download_failed",
}
PROXY_FALLBACK_CODES = {"upstream_bot_check", "upstream_forbidden"}


def base_ydl_options(
    settings: Settings | None = None,
    *,
    youtube_clients: tuple[str, ...] | list[str] | None = None,
    skip_webpage: bool = False,
) -> dict[str, Any]:
    settings = settings or get_settings()
    options: dict[str, Any] = {
        "js_runtimes": available_js_runtimes() or {"deno": {}},
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "socket_timeout": settings.ytdlp_socket_timeout,
        "retries": 3,
        "extractor_retries": 2,
        "cachedir": False,
        "consoletitle": False,
    }
    if settings.ytdlp_proxy:
        options["proxy"] = settings.ytdlp_proxy
    if settings.ytdlp_cookies_file:
        options["cookiefile"] = settings.ytdlp_cookies_file
    if settings.ytdlp_force_ipv4:
        # Equivalent to `yt-dlp --force-ipv4`.
        options["source_address"] = "0.0.0.0"
    extractor_args: dict[str, dict[str, list[str]]] = {}
    if youtube_clients:
        extractor_args["youtube"] = {"player_client": list(youtube_clients)}
    if skip_webpage:
        # Search via the InnerTube API instead of the YouTube results webpage.
        extractor_args["youtubetab"] = {"skip": ["webpage"]}
    if extractor_args:
        options["extractor_args"] = extractor_args
    return options


def _run_extract(url: str, options: dict[str, Any], download: bool, *, log_errors: bool = True) -> dict[str, Any]:
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=download)
    except DownloadError as exc:
        raise translate_ytdlp_error(str(exc), log_warning=log_errors) from exc
    except APIError:
        raise
    except Exception as exc:  # noqa: BLE001 - yt-dlp extractors raise many types
        logger.exception("Unexpected yt-dlp failure")
        raise APIError("download_failed", "The download failed unexpectedly. Please try again.", 500) from exc

    if info and info.get("_type") in ("playlist", "multi_video"):
        entries = [entry for entry in (info.get("entries") or []) if entry]
        if not entries:
            raise APIError(
                "unsupported_url",
                "Playlists, channels and feeds are not supported. Paste a link to a single video.",
                422,
            )
        info = entries[0]

    if not info:
        raise APIError("unsupported_url", "No downloadable media was found at that link.", 422)
    return info


def _format_size(fmt: dict[str, Any] | None, duration: int = 0) -> int | None:
    if not fmt:
        return None
    size = fmt.get("filesize") or fmt.get("filesize_approx")
    try:
        size_int = int(size)
    except (TypeError, ValueError):
        size_int = 0
    if size_int > 0:
        return size_int
    # Many extractors (e.g. YouTube) omit filesize but report a bitrate.
    if duration > 0:
        tbr = fmt.get("tbr") or fmt.get("vbr") or fmt.get("abr")
        try:
            tbr_value = float(tbr)
        except (TypeError, ValueError):
            return None
        if tbr_value > 0:
            return int(tbr_value * 1000 / 8 * duration)
    return None


def _pick_video_format(video_formats: list[dict[str, Any]], target: int) -> dict[str, Any]:
    within = [fmt for fmt in video_formats if int(fmt["height"]) <= target]
    if within:
        return max(
            within,
            key=lambda fmt: (
                int(fmt["height"]),
                float(fmt.get("fps") or 0),
                float(fmt.get("tbr") or fmt.get("vbr") or 0),
            ),
        )
    # Nothing fits under the cap: fall back to the lowest available resolution.
    return min(
        video_formats,
        key=lambda fmt: (
            int(fmt["height"]),
            -float(fmt.get("tbr") or fmt.get("vbr") or 0),
        ),
    )


def build_formats(info: dict[str, Any]) -> list[dict[str, Any]]:
    """Build the curated list of formats the app offers: MP4 1080/720/360 and MP3."""
    raw_formats = info.get("formats") or []
    video_formats: list[dict[str, Any]] = []
    audio_only: list[dict[str, Any]] = []

    for fmt in raw_formats:
        vcodec = fmt.get("vcodec")
        acodec = fmt.get("acodec")
        height = fmt.get("height")
        ext = str(fmt.get("ext") or "").lower()
        if vcodec not in (None, "none") and height and ext not in ("", "none", "mhtml"):
            video_formats.append(fmt)
        elif acodec not in (None, "none") and vcodec in (None, "none"):
            audio_only.append(fmt)

    duration = int(round(float(info.get("duration") or 0)))
    best_audio = max(
        audio_only,
        key=lambda fmt: float(fmt.get("abr") or fmt.get("tbr") or 0),
        default=None,
    )
    audio_size = _format_size(best_audio, duration) or 0

    formats: list[dict[str, Any]] = []
    for target in VIDEO_TARGETS:
        base: dict[str, Any] = {
            "id": f"mp4-{target}",
            "kind": "video",
            "label": f"{target}p",
            "ext": "mp4",
            "quality": f"{target}p",
            "height": target,
            "bitrate": None,
        }
        if not video_formats:
            formats.append(
                {
                    **base,
                    "actual_height": None,
                    "estimated_size": None,
                    "available": False,
                    "note": "No video stream found for this link.",
                }
            )
            continue

        candidate = _pick_video_format(video_formats, target)
        actual_height = int(candidate["height"])
        estimated_size = _format_size(candidate, duration)
        if estimated_size is not None and candidate.get("acodec") in (None, "none") and audio_size:
            estimated_size += audio_size

        if actual_height > target:
            note: str | None = f"Source only offers {actual_height}p"
        elif actual_height < target:
            note = f"Up to {actual_height}p available"
        else:
            note = None

        formats.append(
            {
                **base,
                "actual_height": actual_height,
                "estimated_size": estimated_size,
                "available": True,
                "note": note,
            }
        )

    formats.append(
        {
            "id": "mp3",
            "kind": "audio",
            "label": "MP3",
            "ext": "mp3",
            "quality": f"{AUDIO_BITRATE_KBPS} kbps",
            "height": None,
            "actual_height": None,
            "bitrate": AUDIO_BITRATE_KBPS,
            "estimated_size": int(duration * AUDIO_BITRATE_KBPS * 1000 / 8) if duration > 0 else None,
            "available": True,
            "note": None,
        }
    )
    return formats


# --------------------------------------------------------------------------- #
# Spotify (single tracks, MP3 only)
#
# Spotify's audio streams are DRM-protected, so nothing is downloaded from
# Spotify itself. Public metadata (embed/oEmbed) is used for title, artists,
# duration and cover art, and a matching public audio source is located with
# yt-dlp and converted to a tagged MP3.
# --------------------------------------------------------------------------- #
def _spotify_client(settings: Settings, *, follow_redirects: bool, timeout: float | None = None) -> httpx.Client:
    return httpx.Client(
        timeout=timeout or min(float(settings.ytdlp_socket_timeout), 20.0),
        follow_redirects=follow_redirects,
        headers={"User-Agent": BROWSER_USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
        proxy=settings.ytdlp_proxy or None,
    )


def spotify_track_id(url: str) -> str:
    """Extract the 22-character track id from an open.spotify.com track URL."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if host not in SPOTIFY_TRACK_HOSTS:
        raise APIError("invalid_url", "That Spotify link does not point to a track.", 422)

    segments = [segment for segment in parsed.path.split("/") if segment]
    for index, segment in enumerate(segments):
        key = segment.lower()
        if key in SPOTIFY_UNSUPPORTED_SEGMENTS:
            raise APIError(
                "unsupported_url",
                "Only single Spotify tracks are supported. Paste a link to a song, not an album, playlist or artist.",
                422,
            )
        if key == "track":
            candidate = segments[index + 1] if index + 1 < len(segments) else ""
            if not SPOTIFY_TRACK_ID_RE.fullmatch(candidate):
                raise APIError("invalid_url", "That Spotify track link is not valid.", 422)
            return candidate

    raise APIError(
        "invalid_url",
        "That link is not a Spotify track. Paste a link like https://open.spotify.com/track/…",
        422,
    )


def resolve_spotify_link(url: str, settings: Settings | None = None) -> str:
    """Resolve spotify.link share links, staying on Spotify-owned hosts only."""
    settings = settings or get_settings()
    current = url
    for _ in range(4):
        host = (urlparse(current).hostname or "").lower().rstrip(".")
        if host in SPOTIFY_TRACK_HOSTS:
            return current
        if host not in SPOTIFY_SHORT_HOSTS:
            raise APIError("invalid_url", "That Spotify link does not point to a track.", 422)

        try:
            with _spotify_client(settings, follow_redirects=False, timeout=10.0) as client:
                response = client.head(current)
                if response.status_code >= 400 or "location" not in response.headers:
                    response = client.get(current)
        except httpx.HTTPError as exc:
            logger.warning("Spotify short-link resolution failed: %s", exc)
            raise APIError(
                "upstream_unreachable",
                "Could not resolve that Spotify link. Please try again.",
                502,
            ) from exc

        location = response.headers.get("location")
        if response.status_code in (301, 302, 303, 307, 308) and location:
            current = urljoin(current, location)
            continue
        break

    raise APIError("invalid_url", "That Spotify link could not be resolved to a track.", 422)


def parse_spotify_embed(html: str) -> dict[str, Any]:
    """Extract the track entity from a Spotify embed page's __NEXT_DATA__ block."""
    match = SPOTIFY_NEXT_DATA_RE.search(html or "")
    if not match:
        return {}
    try:
        payload = json.loads(match.group(1))
    except ValueError:
        return {}
    if not isinstance(payload, dict):
        return {}
    page_props = payload.get("props", {}).get("pageProps", {})
    if not isinstance(page_props, dict):
        return {}
    state = page_props.get("state", {})
    data = state.get("data", {}) if isinstance(state, dict) else {}
    entity = data.get("entity") if isinstance(data, dict) else None
    if not isinstance(entity, dict):
        return {}
    if entity.get("type") not in (None, "track"):
        return {}
    return entity


def fetch_spotify_track(url: str, settings: Settings | None = None) -> dict[str, Any]:
    """Fetch public Spotify track metadata without API credentials."""
    settings = settings or get_settings()
    resolved = resolve_spotify_link(url, settings)
    track_id = spotify_track_id(resolved)

    embed_status = 0
    entity: dict[str, Any] = {}
    oembed: dict[str, Any] = {}

    try:
        with _spotify_client(settings, follow_redirects=True) as client:
            embed_response = client.get(f"https://open.spotify.com/embed/track/{track_id}")
            embed_status = embed_response.status_code
            if embed_status == 200:
                entity = parse_spotify_embed(embed_response.text)

            oembed_response = client.get(
                "https://open.spotify.com/oembed",
                params={"url": f"https://open.spotify.com/track/{track_id}"},
            )
            if oembed_response.status_code == 200:
                try:
                    payload = oembed_response.json()
                except ValueError:
                    payload = {}
                if isinstance(payload, dict):
                    oembed = payload
    except httpx.HTTPError as exc:
        logger.warning("Spotify metadata request failed: %s", exc)
        raise APIError(
            "upstream_unreachable",
            "Could not reach Spotify. Please try again in a moment.",
            502,
        ) from exc

    title = str(entity.get("name") or entity.get("title") or oembed.get("title") or "").strip()
    if not title:
        # Spotify answers unknown/invalid ids with either 404 or a 200 "Page not found" shell.
        if embed_status == 404 or (embed_status == 200 and not entity):
            raise APIError("video_unavailable", "This Spotify track was not found or is not available.", 422)
        raise APIError(
            "upstream_unreachable",
            "Could not read this Spotify track's details. Please try again.",
            502,
        )

    artists = [
        str(artist.get("name") or "").strip()
        for artist in (entity.get("artists") or [])
        if isinstance(artist, dict) and artist.get("name")
    ]
    duration = int(round(float(entity.get("duration") or 0) / 1000.0))
    thumbnail = str(oembed.get("thumbnail_url") or "").strip() or None
    release = entity.get("releaseDate")
    year = str(release.get("isoString") or "")[:4] if isinstance(release, dict) else ""
    lead_artist = artists[0] if artists else ""
    search_query = " ".join(part for part in (f"{lead_artist} - {title}" if lead_artist else title, "audio") if part)

    return {
        "id": track_id,
        "url": f"https://open.spotify.com/track/{track_id}",
        "title": title,
        "artists": artists,
        "duration": duration,
        "thumbnail": thumbnail,
        "year": year or None,
        "search_query": search_query,
    }


def build_spotify_formats(duration: int) -> list[dict[str, Any]]:
    """Spotify tracks are audio only: MP4 options are listed as unavailable."""
    formats: list[dict[str, Any]] = []
    for target in VIDEO_TARGETS:
        formats.append(
            {
                "id": f"mp4-{target}",
                "kind": "video",
                "label": f"{target}p",
                "ext": "mp4",
                "quality": f"{target}p",
                "height": target,
                "actual_height": None,
                "bitrate": None,
                "estimated_size": None,
                "available": False,
                "note": "Spotify tracks are audio only.",
            }
        )
    formats.append(
        {
            "id": "mp3",
            "kind": "audio",
            "label": "MP3",
            "ext": "mp3",
            "quality": f"{SPOTIFY_AUDIO_BITRATE_KBPS} kbps",
            "height": None,
            "actual_height": None,
            "bitrate": SPOTIFY_AUDIO_BITRATE_KBPS,
            "estimated_size": int(duration * SPOTIFY_AUDIO_BITRATE_KBPS * 1000 / 8) if duration > 0 else None,
            "available": True,
            "note": "MP3 is matched from a public audio source and tagged with the Spotify track details.",
        }
    )
    return formats


def get_spotify_track_info(url: str, settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    track = fetch_spotify_track(url, settings)
    if track["duration"] > settings.max_duration_seconds:
        raise APIError(
            "video_too_long",
            f"This track is longer than the {settings.max_duration_seconds // 60} minute limit.",
            422,
        )
    return {
        "url": track["url"],
        "platform": "spotify",
        "id": track["id"],
        "title": track["title"],
        "thumbnail": track["thumbnail"],
        "duration": track["duration"],
        "uploader": ", ".join(track["artists"]) or None,
        "view_count": None,
        "formats": build_spotify_formats(track["duration"]),
    }


def score_audio_candidate(entry: dict[str, Any], expected_duration: int) -> float:
    """Rank a YouTube search result for a Spotify track by duration and wording."""
    title = str(entry.get("title") or "").lower()
    channel = str(entry.get("channel") or entry.get("uploader") or "").lower()
    score = 0.0

    duration = entry.get("duration")
    if expected_duration and duration:
        try:
            diff = abs(float(duration) - float(expected_duration))
        except (TypeError, ValueError):
            diff = 0.0
        if diff <= 5:
            score += 5.0
        elif diff <= 15:
            score += 3.0
        elif diff <= 30:
            score += 1.5
        elif diff > 90:
            score -= 5.0
        score -= min(diff / 120.0, 4.0)

    if channel.endswith("- topic") or channel.endswith(" topic"):
        score += 3.0
    if any(token in title for token in ("official audio", "audio", "official video", "music video", "lyrics", "remaster")):
        score += 1.0
    if any(
        token in title
        for token in ("cover", "karaoke", "nightcore", "sped up", "slowed", "reverb", "8d audio", "instrumental", "tribute")
    ):
        score -= 3.0
    return score


def choose_audio_match(entries: list[dict[str, Any]], expected_duration: int = 0) -> dict[str, Any] | None:
    valid = [entry for entry in entries if isinstance(entry, dict) and entry.get("id")]
    if not valid:
        return None
    return max(valid, key=lambda entry: score_audio_candidate(entry, expected_duration))


def rank_audio_candidates(
    entries: list[dict[str, Any]], expected_duration: int = 0, limit: int = 3
) -> list[dict[str, Any]]:
    """Return the best matching search results first so the worker can fall back on failures."""
    valid = [entry for entry in entries if isinstance(entry, dict) and entry.get("id")]
    ranked = sorted(valid, key=lambda entry: score_audio_candidate(entry, expected_duration), reverse=True)
    return ranked[:limit]


def _youtube_search(query: str, settings: Settings, *, skip_webpage: bool) -> dict[str, Any]:
    options = base_ydl_options(settings, skip_webpage=skip_webpage)
    options.update({"skip_download": True, "extract_flat": "in_playlist", "playlistend": SPOTIFY_MATCH_LIMIT})
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            return ydl.extract_info(f"ytsearch{SPOTIFY_MATCH_LIMIT}:{query}", download=False) or {}
    except DownloadError as exc:
        raise translate_ytdlp_error(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - yt-dlp extractors raise many types
        logger.exception("yt-dlp search failed for Spotify track")
        raise APIError("download_failed", "Could not search for a matching audio source. Please try again.", 502) from exc


def resolve_spotify_audio_sources(query: str, expected_duration: int, settings: Settings) -> list[str]:
    """Search for public audio sources matching a Spotify track, best match first."""
    try:
        # The normal search gives the best ranking for track matching.
        info = _youtube_search(query, settings, skip_webpage=False)
    except APIError as exc:
        if exc.code not in RETRYABLE_YOUTUBE_CODES:
            raise
        # On cloud IPs the results webpage may be bot-checked; the InnerTube search
        # API (skip_webpage) often still works, with slightly different ranking.
        logger.warning("YouTube search failed (%s); retrying via the InnerTube search API", exc.code)
        info = _youtube_search(query, settings, skip_webpage=True)

    entries = [entry for entry in (info.get("entries") or []) if entry] if isinstance(info, dict) else []
    candidates = rank_audio_candidates(entries, expected_duration, limit=3)
    if not candidates:
        raise APIError("no_match", "No matching audio source was found for this Spotify track.", 422)
    return [f"https://www.youtube.com/watch?v={candidate['id']}" for candidate in candidates]


def tag_mp3_file(
    file_path: Path,
    title: str,
    artists: list[str],
    year: str | None = None,
    thumbnail_url: str | None = None,
    settings: Settings | None = None,
) -> None:
    """Write ID3 tags (title, artist, year, cover art) to a finished MP3. Best effort."""
    try:
        from mutagen.id3 import APIC, TIT2, TPE1, TDRC
        from mutagen.mp3 import MP3

        audio = MP3(str(file_path))
        if audio.tags is None:
            audio.add_tags()
        tags = audio.tags
        if tags is None:
            return

        tags.add(TIT2(encoding=3, text=title))
        if artists:
            tags.add(TPE1(encoding=3, text=", ".join(artists)))
        if year:
            tags.add(TDRC(encoding=3, text=year))

        if thumbnail_url:
            try:
                settings = settings or get_settings()
                with _spotify_client(settings, follow_redirects=True, timeout=15.0) as client:
                    response = client.get(thumbnail_url)
                if response.status_code == 200 and response.content:
                    mime = (response.headers.get("content-type") or "image/jpeg").split(";")[0].strip() or "image/jpeg"
                    tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=response.content))
            except Exception:  # noqa: BLE001 - cover art is optional
                logger.warning("Could not embed cover art for %s", file_path, exc_info=True)

        tags.save(str(file_path), v2_version=3)
    except Exception:  # noqa: BLE001 - tagging must never fail a finished download
        logger.warning("Could not write MP3 tags for %s", file_path, exc_info=True)


def get_media_info(url: str, settings: Settings | None = None) -> dict[str, Any]:
    """Fetch metadata and available formats for a validated URL."""
    settings = settings or get_settings()
    platform = detect_platform(url)
    if platform == "spotify":
        return get_spotify_track_info(url, settings)

    if platform == "youtube":
        info = extract_youtube_info(url, settings)
    else:
        options = base_ydl_options(settings)
        options["skip_download"] = True
        info = _run_extract(url, options, download=False)

    if info.get("is_live"):
        raise APIError("unsupported_url", "Live streams are not supported.", 422)

    duration = int(round(float(info.get("duration") or 0)))
    if duration > settings.max_duration_seconds:
        raise APIError(
            "video_too_long",
            f"This video is longer than the {settings.max_duration_seconds // 60} minute limit.",
            422,
        )

    thumbnail = info.get("thumbnail")
    if not thumbnail:
        thumbnails = [t for t in (info.get("thumbnails") or []) if t.get("url")]
        if thumbnails:
            thumbnail = thumbnails[-1]["url"]

    formats = build_formats(info)

    uploader = info.get("uploader") or info.get("channel") or info.get("creator")
    return {
        "url": info.get("webpage_url") or url,
        "platform": platform,
        "id": str(info.get("id") or ""),
        "title": (info.get("title") or "Untitled video").strip(),
        "thumbnail": thumbnail,
        "duration": duration,
        "uploader": uploader,
        "view_count": info.get("view_count"),
        "formats": formats,
    }


def build_download_options(
    job_id: str,
    workdir: Path,
    format_id: str,
    settings: Settings,
    progress_hooks: list[Callable[[dict[str, Any]], None]] | None = None,
    postprocessor_hooks: list[Callable[[dict[str, Any]], None]] | None = None,
    audio_bitrate_kbps: int = AUDIO_BITRATE_KBPS,
    youtube_clients: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    """yt-dlp options for downloading and post-processing one job."""
    kind, height = parse_format_id(format_id)
    options = base_ydl_options(settings, youtube_clients=youtube_clients)
    options.update(
        {
            "outtmpl": str(workdir / f"{job_id}.%(ext)s"),
            "paths": {"home": str(workdir), "temp": str(workdir)},
            "overwrites": True,
            "progress_hooks": progress_hooks or [],
            "postprocessor_hooks": postprocessor_hooks or [],
        }
    )

    if kind == "audio":
        options.update(
            {
                "format": "bestaudio/best",
                "postprocessors": [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": str(audio_bitrate_kbps),
                    }
                ],
            }
        )
    else:
        cap = int(height or 1080)
        options.update(
            {
                # Prefer H.264/AAC (widest Android playback support), then any MP4,
                # then any stream under the cap, then unrestricted best available.
                "format": (
                    f"bestvideo[height<={cap}][vcodec^=avc1]+bestaudio[ext=m4a]/"
                    f"bestvideo[height<={cap}][ext=mp4]+bestaudio[ext=m4a]/"
                    f"bestvideo[height<={cap}]+bestaudio/"
                    f"best[height<={cap}]/"
                    "bestvideo[vcodec^=avc1]+bestaudio[ext=m4a]/"
                    "bestvideo+bestaudio/best"
                ),
                "merge_output_format": "mp4",
                "postprocessors": [
                    {"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"},
                ],
            }
        )
    return options


def build_download_filename(title: str | None, kind: str, fallback: str = "vidgrab") -> str:
    ext = EXTENSIONS.get(kind, "mp4")
    cleaned = INVALID_FILENAME_RE.sub(" ", title or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        cleaned = fallback
    cleaned = cleaned[:80].rstrip(" .")
    return f"{cleaned}.{ext}"


def find_output_file(workdir: Path, job_id: str, kind: str) -> Path:
    """Locate the final post-processed file produced by yt-dlp."""
    expected = workdir / f"{job_id}.{EXTENSIONS.get(kind, 'mp4')}"
    if expected.is_file():
        return expected

    ignored_suffixes = (".part", ".ytdl", ".temp", ".json")
    candidates = [
        path
        for path in workdir.glob(f"{job_id}.*")
        if path.is_file() and not path.name.endswith(ignored_suffixes)
    ]
    if not candidates:
        raise APIError("download_failed", "The download finished but no output file was produced.", 500)
    return max(candidates, key=lambda path: path.stat().st_size)


def _extract_youtube_via_proxy(
    url: str,
    settings: Settings,
    proxy: str,
    *,
    clients: tuple[str, ...] | None = None,
    quiet: bool = False,
) -> dict[str, Any]:
    options = base_ydl_options(settings, youtube_clients=clients)
    options.update(
        {
            "skip_download": True,
            "proxy": f"http://{proxy}",
            "socket_timeout": min(float(settings.ytdlp_socket_timeout), 15.0),
            "retries": 0,
            "extractor_retries": 0,
        }
    )
    return _run_extract(url, options, download=False, log_errors=not quiet)


def _validate_proxy_for_youtube(url: str, settings: Settings, proxy: str) -> bool:
    try:
        info = _extract_youtube_via_proxy(url, settings, proxy, clients=("android_vr",), quiet=True)
        return bool(info.get("formats"))
    except Exception:  # noqa: BLE001 - any failure means this proxy is unusable
        return False


def _extract_youtube_via_public_proxy(url: str, settings: Settings) -> tuple[dict[str, Any], str]:
    """Extract YouTube info through a working public proxy (cached in Redis, else discovered)."""
    last_error: APIError | None = None
    for _ in range(2):
        proxies = proxy_pool.load_cached_proxies(settings)
        if not proxies:
            proxies = proxy_pool.discover_proxies(
                settings,
                lambda proxy: _validate_proxy_for_youtube(url, settings, proxy),
            )
        if not proxies:
            break
        for proxy in proxies:
            try:
                info = _extract_youtube_via_proxy(url, settings, proxy, quiet=True)
            except APIError as exc:
                last_error = exc
                logger.warning("YouTube extraction via proxy %s failed (%s)", proxy, exc.code)
                proxy_pool.mark_proxy_failed(settings, proxy)
                continue
            info["__vidgrab_via_proxy"] = proxy
            return info, proxy
    raise last_error or APIError(
        "upstream_bot_check",
        "YouTube is blocking the server's IP and no working fallback proxy was found. Please try again later.",
        502,
    )


def extract_youtube_info(
    url: str,
    settings: Settings,
    *,
    allow_public_proxies: bool | None = None,
) -> dict[str, Any]:
    """Extract YouTube metadata/stream URLs without downloading media.

    Tries yt-dlp's direct connection with alternative player clients first. If
    YouTube bot-checks this server's IP, extraction is retried through a working
    public proxy. The chosen proxy is recorded in ``info["__vidgrab_via_proxy"]``.
    """
    use_public_proxies = (
        settings.ytdlp_public_proxies if allow_public_proxies is None else allow_public_proxies
    )
    last_error: APIError | None = None
    blocked_error: APIError | None = None

    for index, clients in enumerate(YOUTUBE_CLIENT_ATTEMPTS, start=1):
        options = base_ydl_options(settings, youtube_clients=clients)
        options["skip_download"] = True
        try:
            info = _run_extract(url, options, download=False)
            info["__vidgrab_via_proxy"] = None
            return info
        except APIError as exc:
            last_error = exc
            if exc.code in PROXY_FALLBACK_CODES:
                blocked_error = blocked_error or exc
            if exc.code not in RETRYABLE_YOUTUBE_CODES or index == len(YOUTUBE_CLIENT_ATTEMPTS):
                break
            logger.warning(
                "YouTube extraction attempt %d/%d (clients=%s) failed with %s; trying another client",
                index,
                len(YOUTUBE_CLIENT_ATTEMPTS),
                ",".join(clients) if clients else "default",
                exc.code,
            )

    if blocked_error is not None and use_public_proxies and not settings.ytdlp_proxy:
        logger.warning("YouTube bot-checked this server's IP; trying public proxy fallback")
        try:
            info, proxy = _extract_youtube_via_public_proxy(url, settings)
            info["__vidgrab_via_proxy"] = proxy
            logger.info("YouTube extraction succeeded through public proxy %s", proxy)
            return info
        except APIError as proxy_exc:
            logger.warning("Public proxy fallback failed: %s", proxy_exc.code)
            last_error = proxy_exc

    raise blocked_error or last_error or APIError(
        "download_failed", "The download failed unexpectedly. Please try again.", 500
    )


def download_youtube_info(
    info: dict[str, Any],
    *,
    job_id: str,
    workdir: Path,
    format_id: str,
    settings: Settings,
    progress_hooks: list[Callable[[dict[str, Any]], None]] | None = None,
    postprocessor_hooks: list[Callable[[dict[str, Any]], None]] | None = None,
    audio_bitrate_kbps: int = AUDIO_BITRATE_KBPS,
) -> dict[str, Any]:
    """Download media for an already-extracted YouTube info dict (direct from this server)."""
    proxy = info.pop("__vidgrab_via_proxy", None)

    def build(proxy_url: str | None = None) -> dict[str, Any]:
        options = build_download_options(
            job_id=job_id,
            workdir=workdir,
            format_id=format_id,
            settings=settings,
            progress_hooks=progress_hooks,
            postprocessor_hooks=postprocessor_hooks,
            audio_bitrate_kbps=audio_bitrate_kbps,
        )
        if proxy_url:
            options["proxy"] = proxy_url
        return options

    logger.info("Job %s: downloading media directly (%s)", job_id, format_id)
    try:
        with yt_dlp.YoutubeDL(build()) as ydl:
            ydl.process_info(info)
        return info
    except DownloadError as exc:
        message = strip_ansi(str(exc))
        if proxy and ("403" in message or "Forbidden" in message or "unable to download video data" in message):
            logger.warning(
                "Job %s: direct media download failed (%s); retrying through extraction proxy %s",
                job_id,
                message[:160],
                proxy,
            )
            try:
                with yt_dlp.YoutubeDL(build(f"http://{proxy}")) as ydl:
                    ydl.process_info(info)
                return info
            except DownloadError as retry_exc:
                raise translate_ytdlp_error(str(retry_exc)) from retry_exc
        raise translate_ytdlp_error(message) from exc


DIAGNOSTIC_YOUTUBE_CLIENTS: tuple[tuple[str, ...] | None, ...] = (
    None,
    ("android_vr",),
    ("web_embedded",),
    ("web_safari",),
    ("ios",),
    ("mweb",),
    ("tv",),
    ("tv_simply",),
    ("android",),
)


def diagnose_youtube(url: str, settings: Settings | None = None) -> dict[str, Any]:
    """Temporary diagnostics: report which yt-dlp clients work from this host."""
    settings = settings or get_settings()
    client_results: list[dict[str, Any]] = []
    for clients in DIAGNOSTIC_YOUTUBE_CLIENTS:
        options = base_ydl_options(settings, youtube_clients=clients)
        options["skip_download"] = True
        started = time.monotonic()
        entry: dict[str, Any] = {"clients": list(clients) if clients else "default"}
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=False) or {}
            formats = info.get("formats") or []
            entry.update(
                {
                    "ok": True,
                    "format_count": len(formats),
                    "formats": [
                        f"{fmt.get('format_id')}:{fmt.get('ext')}:{fmt.get('vcodec')}:{fmt.get('acodec')}:{fmt.get('height')}"
                        for fmt in formats[:5]
                    ],
                }
            )
        except Exception as exc:  # noqa: BLE001 - diagnostics
            entry.update({"ok": False, "error": strip_ansi(str(exc))[:240]})
        entry["elapsed"] = round(time.monotonic() - started, 1)
        client_results.append(entry)

    search_results: dict[str, Any] = {}
    for label, skip in (("webpage", False), ("skip_webpage", True)):
        options = base_ydl_options(settings, skip_webpage=skip)
        options.update({"skip_download": True, "extract_flat": "in_playlist", "playlistend": 3})
        started = time.monotonic()
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info("ytsearch3:test query", download=False) or {}
            entries = [entry for entry in (info.get("entries") or []) if entry] if isinstance(info, dict) else []
            search_results[label] = {"ok": True, "count": len(entries), "elapsed": round(time.monotonic() - started, 1)}
        except Exception as exc:  # noqa: BLE001 - diagnostics
            search_results[label] = {
                "ok": False,
                "error": strip_ansi(str(exc))[:240],
                "elapsed": round(time.monotonic() - started, 1),
            }

    return {"url": url, "clients": client_results, "search": search_results}
