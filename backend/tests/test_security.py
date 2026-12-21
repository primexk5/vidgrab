import pytest

from app.downloader import parse_format_id
from app.errors import APIError
from app.security import detect_platform, validate_media_url


@pytest.mark.parametrize(
    ("url", "expected_platform"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "youtube"),
        ("https://youtu.be/dQw4w9WgXcQ?t=10", "youtube"),
        ("https://m.youtube.com/shorts/abc123", "youtube"),
        ("https://music.youtube.com/watch?v=abc", "youtube"),
        ("https://www.facebook.com/watch/?v=1234567890", "facebook"),
        ("https://fb.watch/abcDEF/", "facebook"),
        ("https://m.facebook.com/story.php?story_fbid=1&id=2", "facebook"),
        ("https://www.tiktok.com/@user/video/1234567890", "tiktok"),
        ("https://vm.tiktok.com/ZMabcdef/", "tiktok"),
        ("https://vt.tiktok.com/ZSabc/", "tiktok"),
        ("https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", "spotify"),
        ("https://open.spotify.com/intl-en/track/4cOdK2wGLETKBW3PvgPWqT?si=abc123", "spotify"),
        ("https://open.spotify.com/embed/track/4cOdK2wGLETKBW3PvgPWqT", "spotify"),
        ("https://play.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", "spotify"),
        ("https://spotify.link/abcDEF123", "spotify"),
    ],
)
def test_valid_urls_are_normalized(url: str, expected_platform: str) -> None:
    normalized = validate_media_url(f"  {url}  ")
    assert normalized.startswith("https://")
    assert detect_platform(normalized) == expected_platform


def test_fragment_and_http_are_normalized() -> None:
    normalized = validate_media_url("http://youtube.com:80/watch?v=abc#t=30")
    assert normalized == "https://youtube.com/watch?v=abc"


@pytest.mark.parametrize(
    ("url", "expected_code"),
    [
        ("", "invalid_url"),
        ("   ", "invalid_url"),
        ("not a url", "invalid_url"),
        ("ftp://youtube.com/watch?v=abc", "invalid_url"),
        ("javascript:alert(1)", "invalid_url"),
        ("https://user:pass@youtube.com/watch?v=abc", "invalid_url"),
        ("https://youtube.com:8443/watch?v=abc", "invalid_url"),
        ("https://vimeo.com/12345", "unsupported_platform"),
        ("https://twitter.com/user/status/1", "unsupported_platform"),
        ("https://instagram.com/reel/abc", "unsupported_platform"),
        ("https://open.spotify.com.evil.example/track/4cOdK2wGLETKBW3PvgPWqT", "unsupported_platform"),
        ("https://spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", "unsupported_platform"),
        ("https://youtube.com.evil.example/watch?v=abc", "unsupported_platform"),
        ("https://notyoutube.com/watch?v=abc", "unsupported_platform"),
        ("https://evil.example/?next=https://youtube.com/watch?v=abc", "unsupported_platform"),
        ("https://www.youtube.com@evil.example/watch?v=abc", "invalid_url"),
        ("https://youtube.com/watch?v=" + "a" * 3000, "invalid_url"),
        ("https://youtube.com/watch?v=a\nb", "invalid_url"),
    ],
)
def test_invalid_and_unsupported_urls(url: str, expected_code: str) -> None:
    with pytest.raises(APIError) as exc_info:
        validate_media_url(url)
    assert exc_info.value.code == expected_code
    assert exc_info.value.status_code == 422


@pytest.mark.parametrize(
    ("format_id", "expected"),
    [
        ("mp4-1080", ("video", 1080)),
        ("mp4-720", ("video", 720)),
        ("mp4-360", ("video", 360)),
        ("mp3", ("audio", None)),
    ],
)
def test_parse_format_id(format_id: str, expected: tuple[str, int | None]) -> None:
    assert parse_format_id(format_id) == expected


def test_parse_format_id_rejects_unknown() -> None:
    with pytest.raises(APIError) as exc_info:
        parse_format_id("mkv-4k")
    assert exc_info.value.code == "invalid_format"
