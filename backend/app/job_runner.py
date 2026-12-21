"""Run one download job in its own process (used by INLINE_JOBS on Render).

Isolating yt-dlp/ffmpeg in a short-lived process keeps the API process small and
releases all download memory when the job finishes.
"""

from __future__ import annotations

import logging
import sys

from .tasks import process_download


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if len(sys.argv) != 2:
        print("usage: python -m app.job_runner <job_id>", file=sys.stderr)
        return 2
    process_download.run(sys.argv[1])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
