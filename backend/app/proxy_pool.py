"""Free public HTTP proxy discovery for YouTube extraction fallback.

YouTube bot-checks datacenter IPs (Render, Fly, VPS) on its player API, rejecting
every yt-dlp client. When that happens we route only the small extraction request
(fetching formats/stream URLs) through a working public proxy, while the actual
media download stays direct from this server.

Working proxies are cached in Redis for 30 minutes and re-discovered on demand.
Set YTDLP_PUBLIC_PROXIES=false to disable this fallback, or provide your own
YTDLP_PROXY to skip it entirely.
"""

from __future__ import annotations

import concurrent.futures
import json
import logging
import re
import threading
import time
from typing import Callable

import httpx

from .config import Settings
from .storage import create_redis_client

logger = logging.getLogger(__name__)

PROXY_SOURCES = (
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt",
    "https://api.proxyscrape.com/v4/free-proxy-list/get?request=display_proxies&protocol=http&proxy_format=ipport&format=text&timeout=5000",
    "https://raw.githubusercontent.com/roosterkid/openproxylist/main/HTTPS_RAW.txt",
    "https://raw.githubusercontent.com/clarketm/proxy-list/master/proxy-list-raw.txt",
)
PROXY_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}:\d{1,5}$")
CONNECTIVITY_URL = "https://www.youtube.com/generate_204"
CACHE_KEY = "ytdlp:public-proxies"
DISCOVERY_LOCK_KEY = "ytdlp:public-proxies:discovering"
DISCOVERY_FAILED_KEY = "ytdlp:public-proxies:failed"
WARMUP_KEY = "ytdlp:public-proxies:warming"
CACHE_TTL_SECONDS = 1800
DISCOVERY_LOCK_TTL_SECONDS = 180
DISCOVERY_FAILED_TTL_SECONDS = 60
WARMUP_TTL_SECONDS = 240
MAX_PER_SOURCE = 40
MAX_CANDIDATES = 180
CONNECT_WORKERS = 24
CONNECT_TIMEOUT = 4.0
# Strictly one yt-dlp validation process at a time: each one (plus its Node.js
# challenge solver) can use ~150 MB, which matters on a 512 MB instance.
VALIDATE_WORKERS = 1
MAX_VALIDATE = 10
DEFAULT_WANT = 1

_redis_client = None
_memory_cache: dict[str, object] = {"proxies": [], "expires": 0.0}
_discover_lock = threading.Lock()


def _get_redis(settings: Settings):
    global _redis_client
    if _redis_client is None:
        try:
            _redis_client = create_redis_client(settings.redis_url)
        except Exception:  # noqa: BLE001 - fall back to in-memory cache
            logger.warning("Proxy cache: could not create Redis client", exc_info=True)
            return None
    return _redis_client


def load_cached_proxies(settings: Settings) -> list[str]:
    redis_client = _get_redis(settings)
    if redis_client is not None:
        try:
            raw = redis_client.get(CACHE_KEY)
            if raw:
                data = json.loads(raw)
                if isinstance(data, list):
                    return [str(item) for item in data if isinstance(item, str)]
        except Exception:  # noqa: BLE001
            logger.debug("Proxy cache read failed", exc_info=True)

    if float(_memory_cache.get("expires", 0.0)) > time.time():
        return list(_memory_cache.get("proxies", []))  # type: ignore[arg-type]
    return []


def save_cached_proxies(settings: Settings, proxies: list[str]) -> None:
    _memory_cache["proxies"] = list(proxies)
    _memory_cache["expires"] = time.time() + CACHE_TTL_SECONDS
    redis_client = _get_redis(settings)
    if redis_client is not None:
        try:
            redis_client.set(CACHE_KEY, json.dumps(proxies), ex=CACHE_TTL_SECONDS)
        except Exception:  # noqa: BLE001
            logger.warning("Proxy cache write failed", exc_info=True)


def clear_cached_proxies(settings: Settings) -> None:
    _memory_cache["proxies"] = []
    _memory_cache["expires"] = 0.0
    redis_client = _get_redis(settings)
    if redis_client is not None:
        try:
            redis_client.delete(CACHE_KEY)
        except Exception:  # noqa: BLE001
            logger.debug("Proxy cache clear failed", exc_info=True)


def mark_proxy_failed(settings: Settings, proxy: str) -> None:
    """Remove a dead/blocked proxy from the cache so the next call re-discovers."""
    cached = load_cached_proxies(settings)
    if proxy in cached:
        cached = [item for item in cached if item != proxy]
        if cached:
            save_cached_proxies(settings, cached)
        else:
            clear_cached_proxies(settings)


def _fetch_source(url: str) -> list[str]:
    try:
        with httpx.Client(
            timeout=8.0,
            follow_redirects=True,
            trust_env=False,
            headers={"User-Agent": "Mozilla/5.0"},
        ) as client:
            response = client.get(url)
        if response.status_code != 200:
            return []
        return [line.strip() for line in response.text.splitlines() if PROXY_RE.match(line.strip())]
    except Exception:  # noqa: BLE001 - one failing source must not break discovery
        logger.debug("Could not fetch proxy list %s", url, exc_info=True)
        return []


def fetch_proxy_candidates() -> list[str]:
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(PROXY_SOURCES)) as executor:
        lists = list(executor.map(_fetch_source, PROXY_SOURCES))

    candidates: list[str] = []
    seen: set[str] = set()
    for index in range(MAX_PER_SOURCE):
        for source_list in lists:
            if index >= len(source_list):
                continue
            proxy = source_list[index]
            if proxy not in seen:
                seen.add(proxy)
                candidates.append(proxy)
                if len(candidates) >= MAX_CANDIDATES:
                    return candidates
    return candidates


def _check_proxy(proxy: str) -> tuple[str, float] | None:
    """HTTPS connectivity check through the proxy (filters out non-CONNECT/dead proxies)."""
    started = time.monotonic()
    try:
        with httpx.Client(
            proxy=f"http://{proxy}",
            timeout=CONNECT_TIMEOUT,
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": "Mozilla/5.0"},
        ) as client:
            response = client.get(CONNECTIVITY_URL)
            if response.status_code in (200, 204):
                return proxy, time.monotonic() - started
    except Exception:  # noqa: BLE001 - dead proxy
        return None
    return None


def reachable_proxies(candidates: list[str]) -> list[str]:
    results: list[tuple[str, float]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=CONNECT_WORKERS) as executor:
        for result in executor.map(_check_proxy, candidates):
            if result is not None:
                results.append(result)
    results.sort(key=lambda item: item[1])
    return [proxy for proxy, _ in results]


def discover_proxies(
    settings: Settings,
    validate: Callable[[str], bool],
    want: int = DEFAULT_WANT,
) -> list[str]:
    """Fetch public proxy lists, keep reachable ones, validate them with YouTube, cache winners."""
    started = time.monotonic()
    candidates = fetch_proxy_candidates()
    reachable = reachable_proxies(candidates)
    logger.info(
        "Proxy discovery: %d/%d candidates reachable in %.1fs",
        len(reachable),
        len(candidates),
        time.monotonic() - started,
    )

    working: list[str] = []
    for start in range(0, min(len(reachable), MAX_VALIDATE), VALIDATE_WORKERS):
        batch = reachable[start : start + VALIDATE_WORKERS]
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(batch)) as executor:
            results = list(executor.map(validate, batch))
        for proxy, ok in zip(batch, results):
            if ok:
                working.append(proxy)
        if len(working) >= want:
            break

    logger.info(
        "Proxy discovery finished in %.1fs: %d working (%s)",
        time.monotonic() - started,
        len(working),
        ", ".join(working) or "none",
    )
    if working:
        save_cached_proxies(settings, working[: max(want, 2)])
    else:
        clear_cached_proxies(settings)
    return working


def _recently_failed(settings: Settings) -> bool:
    redis_client = _get_redis(settings)
    if redis_client is None:
        return False
    try:
        return bool(redis_client.get(DISCOVERY_FAILED_KEY))
    except Exception:  # noqa: BLE001
        return False


def get_or_discover_proxies(
    settings: Settings,
    validate: Callable[[str], bool],
    want: int = DEFAULT_WANT,
) -> list[str]:
    """Return cached working proxies, running at most one discovery at a time (API + worker).

    Concurrent callers (multiple HTTP requests, or the API and the Celery worker)
    wait for the in-flight discovery and then reuse its cached result instead of
    spawning duplicate yt-dlp processes on a small instance.
    """
    cached = load_cached_proxies(settings)
    if cached:
        return cached
    if _recently_failed(settings):
        return []

    redis_client = _get_redis(settings)
    deadline = time.monotonic() + 100.0

    with _discover_lock:
        cached = load_cached_proxies(settings)
        if cached:
            return cached
        if _recently_failed(settings):
            return []

        acquired = True
        if redis_client is not None:
            try:
                acquired = bool(
                    redis_client.set(DISCOVERY_LOCK_KEY, "1", nx=True, ex=DISCOVERY_LOCK_TTL_SECONDS)
                )
            except Exception:  # noqa: BLE001
                acquired = True

        if not acquired:
            # Another process is discovering. Wait for its result instead of duplicating work.
            while time.monotonic() < deadline:
                time.sleep(1.5)
                cached = load_cached_proxies(settings)
                if cached:
                    return cached
                if _recently_failed(settings):
                    return []
                try:
                    if not redis_client.get(DISCOVERY_LOCK_KEY):
                        break
                except Exception:  # noqa: BLE001
                    break
            return load_cached_proxies(settings)

        try:
            working = discover_proxies(settings, validate, want=want)
            if not working and redis_client is not None:
                try:
                    redis_client.set(DISCOVERY_FAILED_KEY, "1", ex=DISCOVERY_FAILED_TTL_SECONDS)
                except Exception:  # noqa: BLE001
                    pass
            return working
        finally:
            if redis_client is not None:
                try:
                    redis_client.delete(DISCOVERY_LOCK_KEY)
                except Exception:  # noqa: BLE001
                    pass


def mark_warmup_active(settings: Settings) -> None:
    redis_client = _get_redis(settings)
    if redis_client is not None:
        try:
            redis_client.set(WARMUP_KEY, "1", ex=WARMUP_TTL_SECONDS)
        except Exception:  # noqa: BLE001
            logger.debug("Could not set warm-up marker", exc_info=True)


def clear_warmup(settings: Settings) -> None:
    redis_client = _get_redis(settings)
    if redis_client is not None:
        try:
            redis_client.delete(WARMUP_KEY)
        except Exception:  # noqa: BLE001
            logger.debug("Could not clear warm-up marker", exc_info=True)


def wait_for_warmup(settings: Settings, timeout: float = 100.0) -> list[str]:
    """If startup warm-up is running, wait for it and return the cached proxies (or [])."""
    redis_client = _get_redis(settings)
    if redis_client is None:
        return []
    try:
        if not redis_client.get(WARMUP_KEY):
            return []
    except Exception:  # noqa: BLE001
        return []

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        time.sleep(1.5)
        cached = load_cached_proxies(settings)
        if cached:
            return cached
        try:
            if not redis_client.get(WARMUP_KEY):
                break
        except Exception:  # noqa: BLE001
            break
    return load_cached_proxies(settings)
