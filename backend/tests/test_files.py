from pathlib import Path

import pytest

from app.files import content_disposition, parse_range_header
from app.files import build_file_response


@pytest.mark.parametrize(
    ("header", "size", "expected"),
    [
        ("bytes=0-99", 1000, (0, 99)),
        ("bytes=500-", 1000, (500, 999)),
        ("bytes=-200", 1000, (800, 999)),
        ("bytes=0-0", 1000, (0, 0)),
        ("bytes=900-5000", 1000, (900, 999)),
        ("bytes=-5000", 1000, (0, 999)),
    ],
)
def test_parse_range_header_valid(header: str, size: int, expected: tuple[int, int]) -> None:
    assert parse_range_header(header, size) == expected


@pytest.mark.parametrize("header", ["bytes=1000-", "bytes=5-2", "bytes=0-1,5-6", "items=0-5", "bytes=-", "bytes=abc-def"])
def test_parse_range_header_invalid(header: str) -> None:
    with pytest.raises(ValueError):
        parse_range_header(header, 1000)


def test_content_disposition_handles_unicode_and_quotes() -> None:
    header = content_disposition('Título "especial".mp4')
    assert header.startswith('attachment; filename="T')
    assert "filename*=UTF-8''T%C3%ADtulo%20%27especial%27.mp4" in header


def test_build_file_response_full_and_partial(tmp_path: Path) -> None:
    file = tmp_path / "sample.mp4"
    file.write_bytes(bytes(range(100)))

    full = build_file_response(file, "sample.mp4", "video/mp4")
    assert full.status_code == 200
    assert full.headers["accept-ranges"] == "bytes"
    assert full.headers["content-length"] == "100"
    assert full.media_type == "video/mp4"

    partial = build_file_response(file, "sample.mp4", "video/mp4", "bytes=10-19")
    assert partial.status_code == 206
    assert partial.headers["content-range"] == "bytes 10-19/100"
    assert partial.headers["content-length"] == "10"

    invalid = build_file_response(file, "sample.mp4", "video/mp4", "bytes=500-600")
    assert invalid.status_code == 416
    assert invalid.headers["content-range"] == "bytes */100"
