from pathlib import Path

from app.config import get_settings
from app.downloader import (
    build_download_filename,
    build_download_options,
    build_formats,
    find_output_file,
    translate_ytdlp_error,
)
from app.errors import APIError

SAMPLE_INFO = {
    "formats": [
        {"format_id": "137", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 1080, "fps": 30, "filesize": 50_000_000},
        {"format_id": "136", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 720, "fps": 30, "filesize": 25_000_000},
        {"format_id": "135", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 480, "filesize": 10_000_000},
        {"format_id": "134", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 360, "filesize": 6_000_000},
        {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a", "abr": 128, "filesize": 2_000_000},
        {"format_id": "18", "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a", "height": 360, "filesize": 8_000_000},
        {"format_id": "sb0", "ext": "mhtml", "vcodec": "none", "acodec": "none"},
    ]
}


def test_build_formats_offers_three_mp4_qualities_and_mp3() -> None:
    formats = build_formats({**SAMPLE_INFO, "duration": 300})
    by_id = {fmt["id"]: fmt for fmt in formats}
    assert list(by_id) == ["mp4-1080", "mp4-720", "mp4-360", "mp3"]
    assert by_id["mp4-1080"]["actual_height"] == 1080
    assert by_id["mp4-1080"]["estimated_size"] == 50_000_000 + 2_000_000
    assert by_id["mp4-720"]["actual_height"] == 720
    assert by_id["mp4-360"]["actual_height"] == 360
    assert by_id["mp3"]["kind"] == "audio"
    assert by_id["mp3"]["bitrate"] == 192
    assert by_id["mp3"]["estimated_size"] == 300 * 192_000 // 8


def test_build_formats_marks_unavailable_qualities_and_notes_fallbacks() -> None:
    info = {
        "formats": [
            {"ext": "mp4", "vcodec": "avc1", "acodec": "mp4a", "height": 720, "filesize": 9_000_000},
        ],
        "duration": 60,
    }
    by_id = {fmt["id"]: fmt for fmt in build_formats(info)}
    assert by_id["mp4-1080"]["actual_height"] == 720
    assert by_id["mp4-1080"]["note"] == "Up to 720p available"
    assert by_id["mp4-360"]["actual_height"] == 720
    assert by_id["mp4-360"]["note"] == "Source only offers 720p"

    audio_only = build_formats({"formats": [{"ext": "m4a", "vcodec": "none", "acodec": "mp4a", "abr": 128}], "duration": 10})
    unavailable = [fmt for fmt in audio_only if fmt["kind"] == "video"]
    assert all(fmt["available"] is False for fmt in unavailable)


def test_translate_errors() -> None:
    cases = {
        "ERROR: [youtube] abc: Private video. Sign in if you've been granted access": "private_or_restricted",
        "ERROR: [youtube] abc: Video unavailable": "video_unavailable",
        "ERROR: [facebook] This video has been removed": "video_unavailable",
        "ERROR: Unsupported URL: https://example.com": "unsupported_url",
        "ERROR: Unable to download webpage: HTTP Error 429: Too Many Requests": "upstream_rate_limited",
        "ERROR: Unable to download webpage: <urlopen error timed out>": "upstream_unreachable",
        "ERROR: \x1b[0;31mSomething odd happened\x1b[0m": "download_failed",
    }
    for raw, expected in cases.items():
        error = translate_ytdlp_error(raw)
        assert isinstance(error, APIError)
        assert error.code == expected
        assert error.message


def test_download_options_mp4_and_mp3(tmp_path: Path) -> None:
    settings = get_settings()
    video = build_download_options("job1", tmp_path, "mp4-1080", settings)
    assert "height<=1080" in video["format"]
    assert video["merge_output_format"] == "mp4"
    assert video["postprocessors"][0]["key"] == "FFmpegVideoRemuxer"
    assert str(tmp_path / "job1.%(ext)s") == video["outtmpl"]

    audio = build_download_options("job2", tmp_path, "mp3", settings)
    assert audio["format"] == "bestaudio/best"
    assert audio["postprocessors"][0]["key"] == "FFmpegExtractAudio"
    assert audio["postprocessors"][0]["preferredcodec"] == "mp3"


def test_download_filename_and_output_lookup(tmp_path: Path) -> None:
    assert build_download_filename('My / video: "test"?', "video") == "My video test.mp4"
    assert build_download_filename("   ", "audio") == "vidgrab.mp3"
    (tmp_path / "abc.mp4").write_bytes(b"12345")
    assert find_output_file(tmp_path, "abc", "video").name == "abc.mp4"
    (tmp_path / "abc.part").write_bytes(b"ignored")
    assert find_output_file(tmp_path, "abc", "video").name == "abc.mp4"


# --------------------------------------------------------------------------- #
# Spotify
# --------------------------------------------------------------------------- #
import json as _json

import httpx as _httpx
import pytest as _pytest

from app import downloader as _dl
from app.downloader import (
    SPOTIFY_AUDIO_BITRATE_KBPS,
    build_spotify_formats,
    choose_audio_match,
    fetch_spotify_track,
    parse_spotify_embed,
    resolve_spotify_link,
    score_audio_candidate,
    spotify_track_id,
)

SPOTIFY_TRACK_ID = "4cOdK2wGLETKBW3PvgPWqT"
SPOTIFY_ENTITY = {
    "type": "track",
    "name": "Never Gonna Give You Up",
    "artists": [{"name": "Rick Astley"}],
    "duration": 213560,
    "releaseDate": {"isoString": "1987-11-12T00:00:00Z"},
}
SPOTIFY_EMBED_HTML = (
    '<html><body><script id="__NEXT_DATA__" type="application/json">'
    + _json.dumps({"props": {"pageProps": {"state": {"data": {"entity": SPOTIFY_ENTITY}}}}})
    + "</script></body></html>"
)


def test_spotify_track_id_parsing() -> None:
    assert spotify_track_id(f"https://open.spotify.com/track/{SPOTIFY_TRACK_ID}?si=xyz") == SPOTIFY_TRACK_ID
    assert spotify_track_id(f"https://open.spotify.com/intl-en/track/{SPOTIFY_TRACK_ID}") == SPOTIFY_TRACK_ID
    assert spotify_track_id(f"https://open.spotify.com/embed/track/{SPOTIFY_TRACK_ID}") == SPOTIFY_TRACK_ID
    assert spotify_track_id(f"https://play.spotify.com/track/{SPOTIFY_TRACK_ID}") == SPOTIFY_TRACK_ID

    with _pytest.raises(APIError) as album_error:
        spotify_track_id("https://open.spotify.com/album/1234567890abcdefghijkl")
    assert album_error.value.code == "unsupported_url"

    with _pytest.raises(APIError) as playlist_error:
        spotify_track_id("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M")
    assert playlist_error.value.code == "unsupported_url"

    with _pytest.raises(APIError) as bad_id_error:
        spotify_track_id("https://open.spotify.com/track/short")
    assert bad_id_error.value.code == "invalid_url"


def test_build_spotify_formats_is_mp3_only() -> None:
    formats = build_spotify_formats(213)
    by_id = {fmt["id"]: fmt for fmt in formats}
    assert list(by_id) == ["mp4-1080", "mp4-720", "mp4-360", "mp3"]
    assert all(by_id[f"mp4-{q}"]["available"] is False for q in (1080, 720, 360))
    mp3 = by_id["mp3"]
    assert mp3["available"] is True
    assert mp3["bitrate"] == SPOTIFY_AUDIO_BITRATE_KBPS == 320
    assert mp3["quality"] == "320 kbps"
    assert mp3["estimated_size"] == 213 * 320_000 // 8


def test_parse_spotify_embed() -> None:
    entity = parse_spotify_embed(SPOTIFY_EMBED_HTML)
    assert entity["name"] == "Never Gonna Give You Up"
    assert entity["duration"] == 213560
    assert parse_spotify_embed("<html>no data</html>") == {}
    assert parse_spotify_embed(
        '<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"status":404}}}</script>'
    ) == {}


def test_choose_audio_match_prefers_topic_and_duration() -> None:
    entries = [
        {"id": "karaoke", "title": "Never Gonna Give You Up (Karaoke Version)", "channel": "Karaoke Hits", "duration": 213},
        {"id": "topic", "title": "Never Gonna Give You Up", "channel": "Rick Astley - Topic", "duration": 213},
        {"id": "random", "title": "Never Gonna Give You Up", "channel": "Random Uploads", "duration": 260},
        {"id": "cover", "title": "Never Gonna Give You Up (Cover)", "channel": "Some Artist", "duration": 214},
    ]
    best = choose_audio_match(entries, 213)
    assert best is not None
    assert best["id"] == "topic"
    assert score_audio_candidate(entries[1], 213) > score_audio_candidate(entries[0], 213)
    assert choose_audio_match([], 213) is None


class _FakeResponse:
    def __init__(self, status_code: int = 200, text: str = "", headers: dict | None = None, payload: dict | None = None):
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}
        self._payload = payload
        self.content = text.encode()

    def json(self) -> dict:
        return self._payload or {}


def _fake_spotify_client_factory(embed_response: _FakeResponse, oembed_response: _FakeResponse, head_response: _FakeResponse | None = None):
    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, url, params=None, **_kwargs):
            if "embed/track" in url:
                return embed_response
            if "oembed" in url:
                return oembed_response
            return _FakeResponse(404)

        def head(self, url, **_kwargs):
            return head_response or _FakeResponse(404)

    return FakeClient


def test_fetch_spotify_track(monkeypatch: _pytest.MonkeyPatch) -> None:
    embed = _FakeResponse(200, SPOTIFY_EMBED_HTML)
    oembed = _FakeResponse(
        200,
        payload={"title": "Never Gonna Give You Up", "thumbnail_url": "https://i.scdn.co/image/cover"},
    )
    monkeypatch.setattr(_dl.httpx, "Client", _fake_spotify_client_factory(embed, oembed))

    track = fetch_spotify_track(f"https://open.spotify.com/track/{SPOTIFY_TRACK_ID}?si=abc")
    assert track["id"] == SPOTIFY_TRACK_ID
    assert track["url"] == f"https://open.spotify.com/track/{SPOTIFY_TRACK_ID}"
    assert track["title"] == "Never Gonna Give You Up"
    assert track["artists"] == ["Rick Astley"]
    assert track["duration"] == 214  # 213.56 s rounded
    assert track["thumbnail"] == "https://i.scdn.co/image/cover"
    assert track["year"] == "1987"
    assert track["search_query"] == "Rick Astley - Never Gonna Give You Up audio"


def test_fetch_spotify_track_not_found(monkeypatch: _pytest.MonkeyPatch) -> None:
    embed = _FakeResponse(404, "<html>not found</html>")
    oembed = _FakeResponse(404, payload={})
    monkeypatch.setattr(_dl.httpx, "Client", _fake_spotify_client_factory(embed, oembed))
    with _pytest.raises(APIError) as exc_info:
        fetch_spotify_track(f"https://open.spotify.com/track/0000000000000000000000")
    assert exc_info.value.code == "video_unavailable"


def test_fetch_spotify_track_network_error(monkeypatch: _pytest.MonkeyPatch) -> None:
    class FailingClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, *_args, **_kwargs):
            raise _httpx.ConnectError("network down")

    monkeypatch.setattr(_dl.httpx, "Client", FailingClient)
    with _pytest.raises(APIError) as exc_info:
        fetch_spotify_track(f"https://open.spotify.com/track/{SPOTIFY_TRACK_ID}")
    assert exc_info.value.code == "upstream_unreachable"


def test_resolve_spotify_short_link(monkeypatch: _pytest.MonkeyPatch) -> None:
    redirect = _FakeResponse(301, headers={"location": f"https://open.spotify.com/track/{SPOTIFY_TRACK_ID}?si=abc"})
    monkeypatch.setattr(_dl.httpx, "Client", _fake_spotify_client_factory(_FakeResponse(404), _FakeResponse(404), redirect))
    resolved = resolve_spotify_link("https://spotify.link/abcDEF")
    assert resolved == f"https://open.spotify.com/track/{SPOTIFY_TRACK_ID}?si=abc"


def test_fetch_spotify_track_invalid_id_page(monkeypatch: _pytest.MonkeyPatch) -> None:
    # Spotify returns HTTP 200 with a "Page not found" shell for unknown track ids.
    not_found_shell = _FakeResponse(
        200,
        '<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"status":404}}}</script>',
    )
    monkeypatch.setattr(_dl.httpx, "Client", _fake_spotify_client_factory(not_found_shell, _FakeResponse(404, payload={})))
    with _pytest.raises(APIError) as exc_info:
        fetch_spotify_track("https://open.spotify.com/track/0000000000000000000000")
    assert exc_info.value.code == "video_unavailable"


def test_translate_forbidden_error() -> None:
    error = translate_ytdlp_error("ERROR: unable to download video data: HTTP Error 403: Forbidden")
    assert error.code == "upstream_forbidden"
    assert error.status_code == 502


def test_ytdlp_options_enable_installed_js_runtimes(monkeypatch: _pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_dl.shutil, "which", lambda name: "/usr/bin/node" if name == "node" else None)
    runtimes = _dl.available_js_runtimes()
    assert runtimes == {"node": {"path": "/usr/bin/node"}}
    options = _dl.base_ydl_options(get_settings())
    assert options["js_runtimes"] == {"node": {"path": "/usr/bin/node"}}

    monkeypatch.setattr(_dl.shutil, "which", lambda name: None)
    assert "deno" in _dl.base_ydl_options(get_settings())["js_runtimes"]


def test_rank_audio_candidates_orders_best_first() -> None:
    entries = [
        {"id": "random", "title": "Days of Christmas", "channel": "Random", "duration": 260},
        {"id": "official", "title": "DAYS OF CHRISTMAS", "channel": "SWIM Music", "duration": 223},
        {"id": "karaoke", "title": "Days of Christmas (Karaoke)", "channel": "Karaoke Hits", "duration": 220},
    ]
    ranked = _dl.rank_audio_candidates(entries, expected_duration=218, limit=3)
    assert [entry["id"] for entry in ranked] == ["official", "karaoke", "random"]
    assert [entry["id"] for entry in _dl.rank_audio_candidates(entries, 218, limit=2)] == ["official", "karaoke"]


def test_ytdlp_options_force_ipv4_by_default(monkeypatch: _pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("YTDLP_FORCE_IPV4", "true")
    get_settings.cache_clear()
    try:
        options = _dl.base_ydl_options(get_settings())
        assert options["source_address"] == "0.0.0.0"
    finally:
        get_settings.cache_clear()

    monkeypatch.setenv("YTDLP_FORCE_IPV4", "false")
    get_settings.cache_clear()
    try:
        assert "source_address" not in _dl.base_ydl_options(get_settings())
    finally:
        get_settings.cache_clear()


def test_translate_bot_check_before_private_login() -> None:
    raw = "ERROR: [youtube] abc: Sign in to confirm you're not a bot. Use --cookies-from-browser or --cookies for the authentication."
    error = translate_ytdlp_error(raw)
    assert error.code == "upstream_bot_check"
    assert "YTDLP_PROXY" in error.message


def test_spotify_search_falls_back_to_innertube(monkeypatch: _pytest.MonkeyPatch) -> None:
    calls: list[bool] = []

    def fake_search(query: str, settings, *, skip_webpage: bool):
        calls.append(skip_webpage)
        if not skip_webpage:
            raise APIError("upstream_bot_check", "blocked", 502)
        return {"entries": [{"id": "abc123", "title": "Test", "duration": 100}]}

    monkeypatch.setattr(_dl, "_youtube_search", fake_search)
    urls = _dl.resolve_spotify_audio_sources("Test audio", 100, get_settings())
    assert calls == [False, True]
    assert urls == ["https://www.youtube.com/watch?v=abc123"]


def test_extract_youtube_info_retries_other_clients(monkeypatch: _pytest.MonkeyPatch) -> None:
    seen: list[dict] = []

    def fake_extract(url: str, options: dict, download: bool):
        seen.append(options)
        if len(seen) == 1:
            raise APIError("upstream_bot_check", "blocked", 502)
        return {"id": "ok"}

    monkeypatch.setattr(_dl, "_run_extract", fake_extract)
    result = _dl.extract_youtube_info("https://www.youtube.com/watch?v=x", get_settings(), allow_public_proxies=False)
    assert result["id"] == "ok"
    assert result["__vidgrab_via_proxy"] is None
    assert len(seen) == 2
    assert "extractor_args" not in seen[0]
    assert seen[1]["extractor_args"]["youtube"]["player_client"] == ["android_vr"]


def test_extract_youtube_info_uses_public_proxy_when_bot_checked(monkeypatch: _pytest.MonkeyPatch) -> None:
    calls: list[dict] = []

    def fake_extract(url: str, options: dict, download: bool):
        calls.append(options)
        raise APIError("upstream_bot_check", "blocked", 502)

    monkeypatch.setattr(_dl, "_run_extract", fake_extract)
    monkeypatch.setattr(
        _dl,
        "_extract_youtube_via_public_proxy",
        lambda url, settings: ({"id": "proxied", "title": "ok"}, "203.0.113.5:8080"),
    )
    monkeypatch.setenv("YTDLP_PROXY", "")
    get_settings.cache_clear()
    try:
        result = _dl.extract_youtube_info("https://www.youtube.com/watch?v=x", get_settings())
    finally:
        get_settings.cache_clear()
    assert result["id"] == "proxied"
    assert result["__vidgrab_via_proxy"] == "203.0.113.5:8080"
    assert len(calls) == len(_dl.YOUTUBE_CLIENT_ATTEMPTS)


def test_extract_youtube_info_does_not_proxy_real_private_video(monkeypatch: _pytest.MonkeyPatch) -> None:
    calls: list[dict] = []

    def fake_extract(url: str, options: dict, download: bool):
        calls.append(options)
        raise APIError("private_or_restricted", "This video is private.", 422)

    monkeypatch.setattr(_dl, "_run_extract", fake_extract)
    with _pytest.raises(APIError) as exc_info:
        _dl.extract_youtube_info("https://www.youtube.com/watch?v=x", get_settings())
    assert exc_info.value.code == "private_or_restricted"
    assert len(calls) == 1


def test_proxy_pool_cache_roundtrip(monkeypatch: _pytest.MonkeyPatch) -> None:
    import fakeredis

    from app import proxy_pool

    fake = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(proxy_pool, "_redis_client", fake)
    monkeypatch.setitem(proxy_pool._memory_cache, "proxies", [])
    monkeypatch.setitem(proxy_pool._memory_cache, "expires", 0.0)
    settings = get_settings()
    try:
        proxy_pool.save_cached_proxies(settings, ["203.0.113.5:8080", "203.0.113.6:3128"])
        assert proxy_pool.load_cached_proxies(settings) == ["203.0.113.5:8080", "203.0.113.6:3128"]
        proxy_pool.mark_proxy_failed(settings, "203.0.113.5:8080")
        assert proxy_pool.load_cached_proxies(settings) == ["203.0.113.6:3128"]
        proxy_pool.mark_proxy_failed(settings, "203.0.113.6:3128")
        assert proxy_pool.load_cached_proxies(settings) == []
    finally:
        proxy_pool._redis_client = None
