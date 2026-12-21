"""Range-aware file streaming for completed downloads.

Range support matters because the mobile client pauses/resumes transfers with
HTTP Range requests.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

from fastapi.responses import Response, StreamingResponse

CHUNK_SIZE = 256 * 1024
RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


def parse_range_header(header: str, file_size: int) -> tuple[int, int]:
    """Parse a single-range ``Range`` header into inclusive (start, end) offsets.

    Raises ValueError when the range is malformed or unsatisfiable.
    """
    value = header.strip()
    if "," in value:
        raise ValueError("multiple ranges are not supported")
    match = RANGE_RE.match(value)
    if not match:
        raise ValueError("invalid range unit or syntax")

    start_text, end_text = match.groups()
    if start_text == "" and end_text == "":
        raise ValueError("empty range")
    if file_size <= 0:
        raise ValueError("empty file")

    if start_text == "":
        suffix_length = int(end_text)
        if suffix_length <= 0:
            raise ValueError("invalid suffix length")
        start = max(file_size - suffix_length, 0)
        end = file_size - 1
    else:
        start = int(start_text)
        end = file_size - 1 if end_text == "" else min(int(end_text), file_size - 1)

    if start >= file_size or start > end:
        raise ValueError("range not satisfiable")
    return start, end


def content_disposition(filename: str) -> str:
    """Build an RFC 6266 attachment header with an ASCII fallback and UTF-8 name."""
    cleaned = filename.replace("\r", "").replace("\n", "").replace('"', "'")
    ascii_name = cleaned.encode("ascii", "ignore").decode("ascii").strip() or "download"
    encoded = quote(cleaned, safe="")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded}"


def build_file_response(
    path: Path,
    filename: str,
    media_type: str,
    range_header: str | None = None,
) -> Response:
    file_size = path.stat().st_size
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Disposition": content_disposition(filename),
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }

    start, end = 0, file_size - 1
    status_code = 200

    if range_header:
        try:
            start, end = parse_range_header(range_header, file_size)
        except ValueError:
            return Response(
                status_code=416,
                headers={
                    "Content-Range": f"bytes */{file_size}",
                    "Accept-Ranges": "bytes",
                    "Content-Disposition": headers["Content-Disposition"],
                },
            )
        status_code = 206
        headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"

    length = max(end - start + 1, 0) if file_size > 0 else 0
    headers["Content-Length"] = str(length)

    def iter_file():
        with path.open("rb") as handle:
            handle.seek(start)
            remaining = length
            while remaining > 0:
                chunk = handle.read(min(CHUNK_SIZE, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    return StreamingResponse(
        iter_file(),
        status_code=status_code,
        media_type=media_type,
        headers=headers,
    )
