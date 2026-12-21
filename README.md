# VidGrab — Android Video Downloader

A complete, production-oriented video downloader:

- **Mobile app:** Expo SDK 58 / React Native 0.88 / TypeScript, styled entirely with **NativeWind v4 (Tailwind CSS)**, state with **Zustand**, history with **AsyncStorage**, networking with **Axios**.
- **Backend:** **FastAPI** + **yt-dlp** + **ffmpeg** + **Redis** + **Celery** (worker + beat), rate limiting, URL allow-listing, Range-capable file streaming, 1-hour auto-delete, optional proxy, Docker Compose deployment and a daily yt-dlp updater.

Supported sources: **YouTube, Facebook, TikTok and Spotify** (public links only). Formats: **MP4 360p / 720p / 1080p** and **MP3** (192 kbps for video platforms, 320 kbps for Spotify tracks).

> **Layout:** the Expo app lives in `frontend/` and the API in `backend/`. Run all Expo / EAS commands from `frontend/`.
> **Spotify:** Spotify's audio streams are DRM-protected and are never downloaded directly. For a single track link, the backend reads public metadata (title, artists, duration, cover), finds the closest matching public audio via yt-dlp, converts it to MP3 320 kbps and writes ID3 tags + cover art. Albums, playlists and podcasts are rejected.

> **SDK 58 note:** `expo-av` was removed from Expo SDK 58. This project uses its official replacements, `expo-video` (video playback) and `expo-audio` (MP3 playback), plus SDK 58's new `expo-file-system` `File`/`DownloadTask` API and `expo-sharing` incoming-share API.
>
> **Navigation note:** the project came pre-configured with **Expo Router** (which implements React Navigation under the hood). Navigation uses Expo Router's React Navigation bottom tabs: **Home**, **Download**, **History**, plus a modal **Player** screen.

---

## 1. Project structure

```text
video_downloader/
├── frontend/                     # Expo SDK 58 app (React Native + TypeScript + NativeWind v4)
│   ├── app.json                  # Expo config (name, icons, Android package, permissions)
│   ├── app.config.js             # Dynamic config: sharing / media-library / video / audio plugins, EAS project id
│   ├── eas.json                  # EAS build profiles (preview = APK) + EXPO_PUBLIC_API_URL per profile
│   ├── babel.config.js           # babel-preset-expo (jsxImportSource nativewind) + nativewind/babel
│   ├── metro.config.js           # withNativeWind(config, { input: './src/global.css' })
│   ├── tailwind.config.js        # nativewind/preset, darkMode: 'class', brand colors + spacing + fonts
│   ├── nativewind-env.d.ts       # NativeWind className types
│   ├── plugins/withProguardRules.js  # keeps AndroidX WorkManager/Room classes under R8 (release startup fix)
│   ├── tsconfig.json             # @/* and ~/* path aliases to src/
│   ├── .env / .env.example       # EXPO_PUBLIC_API_URL for local development
│   ├── scripts/generate-assets.py# regenerates icon.png, adaptive icons, splash mark
│   ├── assets/images/            # icon, adaptive-icon(-monochrome), splash-icon
│   └── src/
│       ├── global.css            # @tailwind base/components/utilities
│       ├── app/                  # Expo Router routes
│       │   ├── _layout.tsx       # fonts, splash, StatusBar, Stack, share-intent listener
│       │   ├── (tabs)/
│       │   │   ├── _layout.tsx   # Home / Download / History (React Navigation tabs)
│       │   │   ├── index.tsx     # Home: paste link, metadata, format picker, download
│       │   │   ├── download.tsx  # progress, pause/resume, cancel, retry, save status
│       │   │   └── history.tsx   # play, share, delete, save-to-gallery, clear all
│       │   └── player.tsx        # modal video (expo-video) / audio (expo-audio) player
│       ├── components/           # Button, Card, ProgressBar, Input, ThemeToggle, PlatformBadge,
│       │                         # MetadataCard, FormatPicker, HistoryItem, ErrorBanner,
│       │                         # EmptyState, ScreenHeader, GlassBackground, Icon
│       ├── config/index.ts       # API_BASE_URL + app constants
│       ├── hooks/                # useThemeColors, useShareIntent
│       ├── lib/                  # api, device, errors, format, platform (URL + platform detection)
│       ├── store/                # themeStore, historyStore, downloadStore, shareStore (Zustand)
│       ├── theme/colors.ts       # raw palette for navigators / icon color props
│       └── types/                # media.ts, download.ts
├── render.yaml                   # Render Blueprint: one Docker web service (Redis + inline jobs + FastAPI)
├── .github/workflows/keep-alive.yml  # GitHub Actions cron: pings Render /health every 13 minutes
├── cloudflare/keepalive/         # Cloudflare Worker cron (wrangler): reliable 13-minute keep-alive ping
└── backend/
    ├── app/
    │   ├── main.py               # FastAPI app, routes, error handlers, rate-limit deps
    │   ├── config.py             # Settings (env vars / .env)
    │   ├── schemas.py            # Pydantic request/response models
    │   ├── security.py           # strict domain allow-list + platform detection (YouTube/Facebook/TikTok/Spotify)
    │   ├── errors.py             # APIError ({"error": {"code", "message"}})
    │   ├── ratelimit.py          # Redis per-IP fixed-window rate limiter
    │   ├── storage.py            # Redis hash job store + cancel flags
    │   ├── downloader.py         # yt-dlp metadata/formats/options, YouTube client + proxy fallback, Spotify matching, MP3 tagging
    │   ├── proxy_pool.py         # discovers/caches free public proxies for YouTube extraction on bot-checked cloud IPs
    │   ├── tasks.py              # Celery app, download task (incl. Spotify branch), progress reporter, cleanup beat task
    │   ├── job_runner.py         # single-job subprocess used by INLINE_JOBS (Render single-container mode)
    │   └── files.py              # Range-aware StreamingResponse + Content-Disposition
    ├── tests/                    # pytest suite (95 tests, fakeredis, no network needed)
    ├── scripts/
    │   ├── entrypoint.sh         # optional yt-dlp upgrade on container start
    │   ├── start-all.sh          # single-container mode: Redis + FastAPI (+ inline job subprocesses or Celery) for Render/Railway/Fly
    │   └── update_ytdlp.sh       # daily update script (Docker + local modes)
    ├── cron/ytdlp-update.cron    # /etc/cron.d entry
    ├── requirements.txt          # fastapi, celery, redis, yt-dlp[default], httpx[socks], mutagen
    ├── requirements-dev.txt
    ├── Dockerfile
    ├── docker-compose.yml        # redis, api, worker, beat
    ├── .env.example
    └── .dockerignore
```

---

## 2. How a download works

1. **Home → `POST /info`** — the backend validates the URL against the domain allow-list. For YouTube/Facebook/TikTok it asks yt-dlp for metadata; for Spotify it reads public track metadata (embed page + oEmbed) and returns MP3-only formats. The response contains title, thumbnail, duration, uploader and a curated format list (`mp4-360`, `mp4-720`, `mp4-1080`, `mp3`) with real available resolution, notes and estimated sizes.
2. **Home → `POST /download`** — creates a Redis job (`queued`) and enqueues a Celery task. The app switches to the Download tab.
3. **Download screen → `GET /status/{job_id}`** every second — the worker downloads with yt-dlp (`bestvideo[vcodec^=avc1]+bestaudio` preferred, remuxed to MP4; or `FFmpegExtractAudio` to MP3) and merges with ffmpeg. For Spotify jobs it searches for the best matching public audio result (ranking by duration, artist "Topic" channels and title wording), extracts MP3 320 kbps and writes ID3 title/artist/year/cover tags with mutagen.
4. **Device transfer** — when the job is `completed`, the app starts a native `expo-file-system` `DownloadTask` against `GET /file/{job_id}`. The backend supports HTTP `Range`, so **pause/resume** works, and progress is reported to the Download screen.
   - Pausing while the server is still preparing simply pauses status polling.
   - Cancelling calls `DELETE /download/{job_id}` and aborts the native task.
5. **Save** — the finished file is saved to app documents and added to the gallery/media library with `expo-media-library` (`Asset.create`, write-only permission). The entry is stored in AsyncStorage-backed history.
6. **History** — entries can be played (expo-video / expo-audio), shared (`expo-sharing`), re-saved to gallery, or deleted (local file + gallery asset + entry).
7. **Expiry** — finished files and job records expire after `FILE_TTL_SECONDS` (default 3600). Celery beat sweeps files and temp dirs older than the TTL every 60 seconds; Redis keys expire on their own.
8. **Share intent** — links shared to VidGrab from other apps (`ACTION_SEND`, `text/plain`) are read with `useIncomingShare()`, the first supported URL is extracted and auto-loaded on Home.

---

## 3. Backend

### 3.1 Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | API name/version |
| `GET` | `/health` | Redis, ffmpeg, yt-dlp version status |
| `POST` | `/info` | `{ "url": "..." }` → metadata + available formats |
| `POST` | `/download` | `{ "url": "...", "format_id": "mp4-720" }` → `202 { "job_id", "status": "queued" }` |
| `GET` | `/status/{job_id}` | `queued \| downloading \| processing \| completed \| failed \| cancelled \| expired`, progress 0–100, stage, file info, error |
| `GET` | `/file/{job_id}` | Streams the finished file; supports single-range `Range: bytes=…` (206 / 416) |
| `DELETE` | `/download/{job_id}` | Cancels an active job, or deletes a finished file immediately |

Errors always use the same shape:

```json
{ "error": { "code": "private_or_restricted", "message": "This video is private, age-restricted or requires login. Only public videos can be downloaded." } }
```

Error codes: `invalid_url`, `unsupported_platform`, `invalid_format`, `private_or_restricted`, `video_unavailable`, `unsupported_url`, `video_too_long`, `upstream_rate_limited`, `upstream_unreachable`, `download_failed`, `job_not_found`, `job_not_ready`, `job_cancelled`, `file_expired`, `rate_limited`, `queue_unavailable`, `no_match`, `upstream_forbidden`, `invalid_request`.

Quick test:

```bash
curl -s http://localhost:8000/health
curl -s -X POST http://localhost:8000/info -H 'Content-Type: application/json' \
  -d '{"url":"https://www.youtube.com/watch?v=jNQXAC9IVRw"}'
JOB=$(curl -s -X POST http://localhost:8000/download -H 'Content-Type: application/json' \
  -d '{"url":"https://www.youtube.com/watch?v=jNQXAC9IVRw","format_id":"mp4-360"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["job_id"])')
curl -s http://localhost:8000/status/$JOB
curl -s -OJ http://localhost:8000/file/$JOB
```

### 3.2 Security and limits

- **URL allow-list** (`app/security.py`): exact host match for YouTube (`youtube.com`, `www.youtube.com`, `m.youtube.com`, `music.youtube.com`, `youtu.be`, `youtube-nocookie.com`, …), Facebook (`facebook.com`, `www.facebook.com`, `m.facebook.com`, `web.facebook.com`, `mbasic.facebook.com`, `fb.watch`, `fb.com`, …), TikTok (`tiktok.com`, `www.tiktok.com`, `m.tiktok.com`, `vm.tiktok.com`, `vt.tiktok.com`, `v.tiktok.com`) and Spotify (`open.spotify.com`, `play.spotify.com`, `spotify.link`, `www.spotify.link`). Spotify short links are resolved server-side and may only redirect to Spotify track hosts. Credentials in URLs, custom ports, non-http(s) schemes and look-alike domains are rejected. Spotify album/playlist/artist links are rejected by the Spotify parser with `unsupported_url`; only single tracks are accepted, and `/download` only accepts `mp3` for Spotify (`invalid_format` otherwise).
- **Rate limiting** (`app/ratelimit.py`): fixed-window per-IP counters in Redis. Defaults per 60 s: `/info` 30, `/download` 15, `/status` 300, `/file` 60. `X-Forwarded-For` is only trusted when `TRUST_PROXY_HEADERS=true` and the API is behind a reverse proxy.
- **File serving**: paths are only served from the configured downloads directory, with `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`.
- **Limits**: `MAX_DURATION_SECONDS` (default 4 h), live streams and playlists are rejected.

### 3.3 Backend environment variables

| Variable | Default | Notes |
| --- | --- | --- |
| `REDIS_URL` | `redis://localhost:6379/0` | Compose sets `redis://redis:6379/0` |
| `DATA_DIR` | `./data` | Compose sets `/data` (shared volume `downloads`) |
| `FILE_TTL_SECONDS` | `3600` | Auto-delete after this many seconds |
| `JOB_TTL_SECONDS` | `3600` | TTL for unfinished/failed job records |
| `YTDLP_PROXY` | empty | e.g. `http://user:pass@proxy-host:8080` or `socks5://host:1080` |
| `YTDLP_COOKIES_FILE` | empty | Netscape cookies file for login-required/age-restricted videos (mount it into the containers, e.g. `/data/cookies.txt`) |
| `YTDLP_SOCKET_TIMEOUT` | `30` | yt-dlp socket timeout |
| `YTDLP_FORCE_IPV4` | `true` | Forces yt-dlp over IPv4 (`--force-ipv4`); prevents hangs on hosts with broken IPv6. Set `false` on IPv6-only servers |
| `YTDLP_PUBLIC_PROXIES` | `true` | When YouTube bot-checks the server's IP (Render, Fly, VPS), yt-dlp's small extraction request is routed through a free public proxy discovered and cached automatically (30 min TTL); the media itself is still downloaded directly. Ignored when `YTDLP_PROXY` is set. Set `false` to disable |
| `INLINE_JOBS` | `0` (`1` in start-all.sh/render.yaml) | `1` runs each download job as an isolated subprocess inside the API container instead of Celery. Used on Render's 512 MB free instance; the API also runs the 60 s cleanup loop in this mode |
| `MAX_DURATION_SECONDS` | `14400` | Maximum allowed media duration |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Rate limit window |
| `INFO_RATE_LIMIT`, `DOWNLOAD_RATE_LIMIT`, `STATUS_RATE_LIMIT`, `FILE_RATE_LIMIT`, `DEFAULT_RATE_LIMIT` | `30 / 15 / 300 / 60 / 180` | Requests per IP per window |
| `TRUST_PROXY_HEADERS` | `false` | Set `true` behind Caddy/Nginx that overwrites `X-Forwarded-For` |
| `CORS_ORIGINS` | `*` | Comma-separated origins |
| `AUTO_UPDATE_YTDLP` | `1` (compose) | Upgrade yt-dlp in the venv whenever API/worker containers start |

### 3.4 Run the backend locally (without Docker)

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Terminal 1 - Redis (or: docker run --rm -p 6379:6379 redis:7-alpine)
redis-server --port 6379

# Terminal 2 - API
export REDIS_URL=redis://localhost:6379/0 DATA_DIR=./data
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 3 - worker (add -B instead of a separate beat process for local dev)
celery -A app.tasks worker --loglevel=INFO --concurrency=2

# Terminal 4 - beat (periodic 1-hour cleanup)
celery -A app.tasks beat --loglevel=INFO
```

Requirements: Python 3.12+, `ffmpeg` on `PATH` (`sudo apt install ffmpeg`), and a JavaScript runtime for yt-dlp: **Node.js 22+** (`node --version` ≥ 22) or **Deno 2.3+**. Current yt-dlp releases use it to solve YouTube's JS challenges; without it, some YouTube and Spotify-matched downloads fail with `HTTP Error 403: Forbidden`. The Docker image installs Node.js 22 automatically. On the Android emulator the API is reachable at `http://10.0.2.2:8000`; on a physical device use your computer's LAN IP or an HTTPS tunnel / deployed VPS.

Run tests:

```bash
cd backend
pip install -r requirements-dev.txt
pytest -q          # 95 tests, uses fakeredis; no network required
```

### 3.5 Run the backend with Docker Compose

```bash
cd backend
cp .env.example .env        # optional: edit proxy / limits / TTL
docker compose up -d --build
docker compose ps
curl -s http://localhost:8000/health
curl -s http://localhost:8000/docs   # OpenAPI docs
docker compose logs -f worker
```

Services:

- `redis` — job store, cancel flags, rate-limit counters, Celery broker.
- `api` — FastAPI on port `8000` (`API_BIND` / `API_PORT` control the published port).
- `worker` — Celery worker with ffmpeg (`WORKER_CONCURRENCY`, default 2).
- `beat` — Celery beat, runs `cleanup_expired_files` every 60 s.

`api` and `worker` share the `downloads` Docker volume mounted at `/data`. The worker explicitly writes finished files to `/data/downloads`, and the API streams them from there.

---

## 4. Deploying the backend on a VPS

1. **Provision** a small Ubuntu 22.04/24.04 VPS (2 vCPU / 2 GB RAM is enough for a few concurrent 1080p jobs) and point a DNS `A` record (e.g. `api.yourdomain.com`) at it.
2. **Install Docker** (official convenience script or your distro packages) and open ports 22, 80, 443 in the firewall/security group. Keep port 8000 closed to the public.
3. **Upload the backend:**
   ```bash
   sudo mkdir -p /opt/vidgrab && sudo chown "$USER" /opt/vidgrab
   git clone https://github.com/primexk5/vidgrab.git /opt/vidgrab   # or scp -r backend/ user@server:/opt/vidgrab/backend
   cd /opt/vidgrab/backend
   cp .env.example .env
   nano .env                                  # set YTDLP_PROXY if needed, keep API_BIND=127.0.0.1
   docker compose up -d --build
   ```
   With `API_BIND=127.0.0.1`, the API is only reachable through the reverse proxy. If you skip the proxy for a quick test, set `API_BIND=0.0.0.0` (not recommended for production; and remember the preview APK needs HTTPS anyway).
4. **HTTPS reverse proxy (Caddy is the shortest path):**
   ```bash
   sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https
   curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
   curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt | sudo tee /etc/apt/sources.list.d/caddy-stable.list
   sudo apt update && sudo apt install -y caddy
   ```
   `/etc/caddy/Caddyfile`:
   ```caddyfile
   api.yourdomain.com {
       encode zstd gzip
       reverse_proxy 127.0.0.1:8000
   }
   ```
   ```bash
   sudo systemctl reload caddy
   ```
   Caddy obtains a TLS certificate automatically. Then set `TRUST_PROXY_HEADERS=true` in `.env` and `docker compose up -d` so rate limiting sees real client IPs.
   <br>Nginx alternative: `proxy_pass http://127.0.0.1:8000;` with `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;` and `client_max_body_size 0; proxy_buffering off;` (streaming works better unbuffered), TLS via certbot.
5. **Verify:**
   ```bash
   curl -s https://api.yourdomain.com/health
   curl -s -X POST https://api.yourdomain.com/info -H 'Content-Type: application/json' \
     -d '{"url":"https://www.youtube.com/watch?v=jNQXAC9IVRw"}'
   ```
6. **Daily yt-dlp updates:** install the cron file; it runs `scripts/update_ytdlp.sh` at 04:15 UTC. In Docker mode the script recreates `api` and `worker`; their entrypoint upgrades `yt-dlp[default]` in the image venv before starting, so extractor fixes are picked up without rebuilding and the API/worker reload the new version.
   ```bash
   sudo cp /opt/vidgrab/backend/cron/ytdlp-update.cron /etc/cron.d/vidgrab-ytdlp-update
   sudo chmod 0644 /etc/cron.d/vidgrab-ytdlp-update
   # adjust the path inside the file if the repo is not at /opt/vidgrab
   sudo /opt/vidgrab/backend/scripts/update_ytdlp.sh     # test it once now
   docker compose exec worker python -c "import yt_dlp; print(yt_dlp.version.__version__)"
   ```
   For local (non-Docker) installs, run `PYTHON_BIN=/path/to/venv/bin/python scripts/update_ytdlp.sh` and restart the API/worker services afterwards.
7. **Logs / operations:**
   ```bash
   docker compose logs -f api worker beat
   docker compose restart worker
   docker compose pull && docker compose up -d --build   # update base image/deps
   ```
8. **Backups:** none needed for `/data` (files self-delete); `.env` is the only config to keep.


### 4.1 Option B — Render (single Docker web service)

Render runs each service on its own filesystem, so the API and download jobs must live in **one** container: `scripts/start-all.sh` starts Redis (localhost) and uvicorn together, and by default (`INLINE_JOBS=1`) runs each download job as an isolated subprocess inside that same container, so `/data` is shared. (Set `INLINE_JOBS=0` to run a Celery worker inside the container instead.) Everything listens on Render's `$PORT`.

**Blueprint (easiest):** push this repository to GitHub/GitLab, then in Render choose **New → Blueprint**, select the repo, and apply. `render.yaml` creates a Docker web service `vidgrab-api` with:
- Root directory `backend`, Dockerfile `./Dockerfile`, Docker command `/app/scripts/start-all.sh`
- `DATA_DIR=/data`, `REDIS_URL=redis://127.0.0.1:6379/0`, `TRUST_PROXY_HEADERS=true`, `YTDLP_FORCE_IPV4=true`, `YTDLP_PUBLIC_PROXIES=true`, `INLINE_JOBS=1`, `AUTO_UPDATE_YTDLP=1`, `WORKER_CONCURRENCY=1`
- Health check `/health`, plan `free`

**Manual setup:** New → Web Service → Deploy from Git → Runtime **Docker**, Root Directory `backend`, Dockerfile `./Dockerfile`, Docker Command `/app/scripts/start-all.sh`; add the environment variables above; health check path `/health`.

When deploy finishes, Render gives you a URL like `https://vidgrab-api.onrender.com`. Verify it:

```bash
curl -s https://vidgrab-api.onrender.com/health
curl -s -X POST https://vidgrab-api.onrender.com/info -H 'Content-Type: application/json' \
  -d '{"url":"https://www.youtube.com/watch?v=jNQXAC9IVRw"}'
```

Then put that URL into `frontend/eas.json` (`build.preview.env.EXPO_PUBLIC_API_URL`) and build the APK from `frontend/`.

Notes for Render:
- **Single-container mode:** `render.yaml` / `start-all.sh` set `INLINE_JOBS=1`. Each download runs in its own short-lived Python process (`app/job_runner.py`) inside the API container, and the API runs the cleanup loop itself. This avoids a separate Celery worker/beat process, which is needed to fit Render's 512 MB free instance.
- **YouTube bot-check fallback:** Render's shared IPs get “Sign in to confirm you're not a bot” from YouTube for every yt-dlp client. With `YTDLP_PUBLIC_PROXIES=true` (default), the backend automatically fetches public proxy lists, validates a working proxy, caches it in Redis for 30 minutes, and routes **only the small yt-dlp extraction request** through it. The media is then downloaded directly from Render. On startup the API pre-warms this cache in the background, so the first requests after a deploy/cold start may take a bit longer. For production, set `YTDLP_PROXY` to your own reliable proxy (public proxies are best-effort and can be slow/rate-limited) or mount `cookies.txt` and set `YTDLP_COOKIES_FILE`.
- **Free plan speed:** 0.1 CPU is slow — expect roughly 1–3 minutes per download (YouTube extraction through the fallback proxy ~40–60 s, then FFmpeg conversion for MP3). The APK uses a 180 s request timeout for `/info`/`/download`.
- **Free plan keep-alive:** the service sleeps after ~15 minutes without traffic; the first request afterwards takes ~30–60 s (cold start) and restarts the container (in-progress jobs are lost, Redis is empty again). A **Cloudflare Worker cron** (`cloudflare/keepalive/`) pings `https://vidgrab-w3nx.onrender.com/health` every 13 minutes (minutes 2, 15, 28, 41, 54 UTC) and retries 3× with an 8 s delay for cold starts. It is deployed at `https://vidgrab-keepalive.claudecode7f.workers.dev` (a GET to that URL pings on demand). To redeploy or move it to another backend URL:
  ```bash
  cd cloudflare/keepalive
  # edit BACKEND_URL in wrangler.jsonc if needed
  npx wrangler deploy
  ```
  A GitHub Actions workflow (`.github/workflows/keep-alive.yml`) is also included as a backup; it uses the repository variable `RENDER_BACKEND_URL` (falling back to `https://vidgrab-api.onrender.com`). Note that GitHub sometimes delays scheduled workflows and can disable them after long repo inactivity, which is why the Cloudflare Worker is the primary keep-alive.
- **Keep-alive caveats:** GitHub can delay scheduled workflows by a few minutes during peak load (the cold-start curl timeout is 90 s so a delayed ping still wakes the service), and GitHub disables schedules in **public** repositories after 60 days without repository activity (push a commit or run the workflow manually to re-enable it). GitHub Actions minutes are free for public repositories; for a private repo the 13-minute schedule would exceed the 2,000 free minutes/month. For an always-on production backend use Render's Starter plan, or point a free external monitor (UptimeRobot, cron-job.org) at `/health` instead of relying on GitHub Actions.
- **yt-dlp updates:** `AUTO_UPDATE_YTDLP=1` makes the container upgrade `yt-dlp[default]` on every start (useful after Render restarts/redeploys); set it to `0` for faster cold starts.
- **Proxy/cookies:** add `YTDLP_PROXY` (and optionally upload a cookies file for `YTDLP_COOKIES_FILE`) in Render's environment if you want stable production downloads instead of the public-proxy fallback.

## 5. Mobile app

### 5.1 Dependencies and install commands

The base project already had Expo SDK 58, Expo Router, NativeWind, Reanimated, Safe Area Context, AsyncStorage, expo-file-system, expo-sharing, expo-font, etc. The requested Tailwind/NativeWind setup commands are:

```bash
npx expo install nativewind react-native-reanimated react-native-safe-area-context
npm i -D tailwindcss@3
```

Additional packages installed for these features:

```bash
npx expo install expo-media-library expo-intent-launcher expo-video expo-audio expo-clipboard @expo/vector-icons
npm i zustand axios
npm i react-native-css-interop@0.2.7   # explicit so pnpm hoists NativeWind's jsx-runtime
npm i -D @babel/plugin-transform-react-jsx@7.29.17   # pnpm does not hoist this preset plugin
```

(With pnpm use `pnpm expo install …`, `pnpm add zustand axios`, `pnpm add react-native-css-interop@0.2.7`, `pnpm add -D @babel/plugin-transform-react-jsx@7.29.17`. Run these from `frontend/`. `expo-av` is intentionally not installed: it no longer exists in SDK 58.)

NativeWind is fully configured:

- `tailwind.config.js` — `presets: [require('nativewind/preset')]`, `darkMode: 'class'`, content paths for `src/app`, `src/components` and `src/**`, brand colors (`brand.*`, `accent.*`, `success`, `warning`, `danger`, platform colors), custom spacing (`4.5`, `5.5`, `13`, `15`, `18`, `22`), fonts, radii.
- `babel.config.js` — `['babel-preset-expo', { jsxImportSource: 'nativewind' }]` and `'nativewind/babel'`.
- `metro.config.js` — `withNativeWind(config, { input: './src/global.css' })`.
- `src/global.css` — Tailwind directives; imported once in `src/app/_layout.tsx`.
- `nativewind-env.d.ts` — className typings.

### 5.2 Configure the API URL

The app reads `EXPO_PUBLIC_API_URL` (no trailing slash).

- **Local development:** create `frontend/.env` from `frontend/.env.example`.
  - Android emulator: `EXPO_PUBLIC_API_URL=http://10.0.2.2:8000`
  - Physical device on the same Wi-Fi: `EXPO_PUBLIC_API_URL=http://<your-computer-LAN-IP>:8000` (debug/Expo Go allow cleartext HTTP; **release/preview APKs do not**, so use HTTPS for those).
  - Physical device over USB (Expo Go): `adb reverse tcp:8000 tcp:8000` then `EXPO_PUBLIC_API_URL=http://127.0.0.1:8000`.
- **EAS builds:** edit `frontend/eas.json` and replace `https://your-backend-domain.example.com` in the `env` block of `development`, `preview` and `production` with your VPS URL. (You can instead remove the inline env and create an EAS environment variable with `eas env:create`.)

### 5.3 Run the app

```bash
cd frontend
npm install            # or: pnpm install
npx expo start         # scan QR with Expo Go, or press "a" for an Android emulator
```

For the share intent, MediaLibrary permissions, custom icons and full native behavior, use a **development build** or the **preview APK** — Expo Go does not include this project's manifest changes (share-target intent filter).

```bash
cd frontend
npx expo run:android            # local debug build (requires Android SDK + JDK)
# or build a development client in the cloud:
eas build -p android --profile development
```

> **Expo Go + gallery saving:** on Android 13+, Expo Go cannot grant full media-library access to `expo-media-library`, so `saveToGallery` fails there. The download still succeeds and is kept inside VidGrab, with a "Try saving again" button. Use a development build or preview APK to save directly to the gallery.

### 5.4 Features → implementation map

| Feature | Where |
| --- | --- |
| Paste link, clipboard paste, platform chips | `src/app/(tabs)/index.tsx`, `src/lib/platform.ts` |
| Share intent from other apps | `app.config.js` (`expo-sharing` plugin: `ACTION_SEND text/plain`), `src/hooks/useShareIntent.ts`, `src/store/shareStore.ts` |
| Auto-detect platform + fetch metadata | `detectPlatform()`, `fetchMediaInfo()` → `POST /info` (Spotify metadata via embed page + oEmbed) |
| Spotify MP3 (single tracks) | Backend `fetch_spotify_track()`, `resolve_spotify_audio_source()`, `tag_mp3_file()`; app `FormatPicker` shows an audio-only MP3 view when no video stream exists |
| Format & quality selection | `src/components/FormatPicker.tsx` (MP4 360p/720p/1080p or MP3) |
| Progress bar, pause/resume, cancel, retry | `src/store/downloadStore.ts`, `src/app/(tabs)/download.tsx`, `ProgressBar` |
| Background download | Native `File.createDownloadTask(..., { sessionType: 'background' })` (expo-file-system). iOS continues while suspended; Android keeps the native task in the app process and the server holds the file for 1 hour so Retry resumes/restarts cleanly. |
| Save to gallery / Downloads | `saveToGallery()` → `MediaLibrary.getPermissionsAsync(true, ['video'|'audio'])` → `MediaLibrary.Asset.create()` |
| Android 13+ storage permissions | `expo-media-library` plugin (`READ_MEDIA_VIDEO`, `READ_MEDIA_AUDIO`, `READ_EXTERNAL_STORAGE`/`WRITE_EXTERNAL_STORAGE` capped at API 32), write-only runtime requests, `openAppSettings()` via `expo-intent-launcher` when permanently denied |
| History with play / share / delete | `src/app/(tabs)/history.tsx`, `HistoryItem`, `player.tsx` (expo-video / expo-audio), `expo-sharing` |
| Dark/light theme + manual toggle | `darkMode: 'class'` + `colorScheme.set()` in `themeStore.ts`, `ThemeToggle` (System / Light / Dark), persisted in Zustand + AsyncStorage |
| Error handling (private, removed, unsupported) | Backend `translate_ytdlp_error()`; app `ErrorBanner`, `errorTitle()`, `normalizeApiError()` |
| Zustand state + AsyncStorage history | `src/store/*` |

### 5.5 Permissions and manifest

Configured in `app.json` + `app.config.js`:

- `INTERNET`
- From `expo-media-library` plugin: `READ_MEDIA_VIDEO`, `READ_MEDIA_AUDIO`, `READ_MEDIA_VISUAL_USER_SELECTED`, `READ_EXTERNAL_STORAGE` and `WRITE_EXTERNAL_STORAGE` (max SDK 32)
- `MODIFY_AUDIO_SETTINGS` (audio playback)
- Explicitly **blocked** because unused libraries declare them: `RECORD_AUDIO`, `ACCESS_COARSE_LOCATION`, `ACCESS_FINE_LOCATION`
- `expo-sharing` plugin adds the Android share target: `ACTION_SEND` + `ACTION_SEND_MULTIPLE` for `text/plain`, plus `share_into_scheme` string/resource used by `useIncomingShare()`.

Regenerate icons/splash mark if you like: `python3 scripts/generate-assets.py` (needs Pillow).

---

## 6. Build an APK with EAS

Prerequisites: an Expo account, `eas-cli` (`npm install -g eas-cli` or `npx eas-cli@latest`), and the backend reachable over **HTTPS**.

```bash
cd frontend

# 1. Install deps and log in
npm install
npx eas-cli@latest login

# 2. Link the project (creates/links the EAS project)
npx eas-cli@latest init
#    app.config.js is dynamic, so eas init may not write the project id automatically.
#    If it prints a project id, add it to eas.json in every profile's "env":
#      "EXPO_PUBLIC_EAS_PROJECT_ID": "<project-id>"
#    (or export EXPO_PUBLIC_EAS_PROJECT_ID=<project-id> before building).

# 3. Set your backend URL in frontend/eas.json  ->  build.preview.env.EXPO_PUBLIC_API_URL
#    e.g. "EXPO_PUBLIC_API_URL": "https://api.yourdomain.com"

# 4. Verify locally before spending a build
npx tsc --noEmit
npx expo lint
npx expo config --type public

# 5. Build the installable APK (profile "preview" sets android.buildType = "apk")
npx eas-cli@latest build -p android --profile preview
```

Short form:

```bash
eas build -p android --profile preview
```

When the build finishes, EAS prints a URL and a QR code; the APK can be downloaded from the Expo dashboard or installed directly on a device. Both `preview` and `production` build arm64-v8a-only APKs (smaller/faster; compatible with modern Android phones including the tested Xiaomi). The release build keeps AndroidX WorkManager/Room classes via `plugins/withProguardRules.js` so R8 cannot break `InitializationProvider` at startup.

Optional local verification build (no EAS, requires Android SDK + JDK 17/21):

```bash
cd frontend
npx expo prebuild --platform android
cd android && ./gradlew assembleRelease
# APK: android/app/build/outputs/apk/release/app-release.apk
```

---

## 7. Common failures and fixes

### Backend / yt-dlp

| Symptom | Cause | Fix |
| --- | --- | --- |
| Jobs hang on `Finding matching audio` / `Downloading` for minutes | The host has broken IPv6 routing and yt-dlp is stuck on an IPv6 `SYN-SENT` connection | Keep `YTDLP_FORCE_IPV4=true` (default). Check with `ss -tnp \| grep SYN-SENT`; only set `YTDLP_FORCE_IPV4=false` on IPv6-only networks. |
| Render/cloud host: all downloads fail with `upstream_bot_check` (YouTube “Sign in to confirm you're not a bot”) | YouTube bot-checks datacenter IPs for every yt-dlp player client (confirmed on Render via client diagnostics) | The backend now falls back automatically: `YTDLP_PUBLIC_PROXIES=true` discovers a working free proxy for the extraction request only (cached 30 min) and downloads media directly. First request after a restart can take ~1–2 min; if it still fails, add your own `YTDLP_PROXY` or `YTDLP_COOKIES_FILE` in Render. |
| `upstream_forbidden` — `unable to download video data: HTTP Error 403: Forbidden` | (1) No JS runtime available to yt-dlp (it warns `No supported JavaScript runtime could be found`), or (2) the source video is region/age-restricted, or (3) the server IP is blocked | Install Node.js 22+ or Deno 2.3+ on the host (the Docker image already includes Node 22); the worker log at startup prints `js-runtimes ...`. For Spotify, the worker automatically retries the next-best match when one candidate returns 403. If all candidates fail, update yt-dlp (`scripts/update_ytdlp.sh`) or configure `YTDLP_PROXY`. |
| `Sign in to confirm you're not a bot`, HTTP 403, `Private video`, or sudden failures on all YouTube links | The VPS/datacenter IP is blocked or rate-limited by YouTube | Configure `YTDLP_PROXY` (ideally a residential/mobile proxy in a supported region) in `backend/.env`, then `docker compose up -d`. Lower `WORKER_CONCURRENCY` to 1–2. As a fallback, export cookies from a logged-in browser to a Netscape `cookies.txt`, mount it into the containers (e.g. `./cookies.txt:/data/cookies.txt:ro`) and set `YTDLP_COOKIES_FILE=/data/cookies.txt`. Prefer YouTube's official API/ToS-compliant alternatives for heavy production use. |
| `upstream_rate_limited` (429 from the platform) | Platform temporarily throttling the server IP | Wait a few minutes, reduce concurrency, rotate/upgrade proxy. Our own per-IP limit returns `rate_limited` with a `Retry-After` header — that is separate. |
| Everything fails right after a YouTube/TikTok/Facebook change | yt-dlp extractor breakage | Run `scripts/update_ytdlp.sh` (or `docker compose restart api worker` with `AUTO_UPDATE_YTDLP=1`), verify with `docker compose exec worker yt-dlp --version`, and check `docker compose logs -f worker`. The cron file keeps this daily. If a brand-new yt-dlp release itself is broken, pin the previous version in `requirements.txt`, rebuild, and wait for the next release. |
| `ffmpeg not found` / merge or MP3 conversion fails | ffmpeg missing outside Docker | Install ffmpeg on the host (`sudo apt install ffmpeg`); `/health` reports `"ffmpeg": false` when missing. |
| `/status` works but `/file` returns 404 `file_expired` | File was auto-deleted after 1 hour | Download again; this is expected. Check `FILE_TTL_SECONDS` if you need a longer window. |
| Jobs stay `queued` forever | Worker or beat not running / wrong `REDIS_URL` | `docker compose ps`, `docker compose logs worker`; make sure worker and API point to the same Redis. |
| Rate limited too aggressively behind Cloudflare/Nginx | All requests appear to come from the proxy IP | Set `TRUST_PROXY_HEADERS=true` (only when the API is not directly exposed) so `X-Forwarded-For` is used. |
| Facebook / TikTok says login required, private, or unavailable | Platform requires auth or the post is region-locked/deleted | Public videos only. For login-required posts, use `YTDLP_COOKIES_FILE`. Region blocks usually need a proxy in the right country. |
| `queue_unavailable` (503) | Redis/broker down | Restart Redis: `docker compose restart redis`. |
| Spotify album/playlist/artist link rejected (`unsupported_url`) | Only single tracks are supported | Open the song itself in Spotify, Share → Copy link, and paste the `open.spotify.com/track/…` (or `spotify.link/…`) link. |
| Spotify job fails with `no_match` | yt-dlp search returned no usable public audio match (or YouTube is blocking the server IP) | Retry; if it keeps happening check the worker log and fix YouTube access (`YTDLP_PROXY` / cookies / updated yt-dlp). |
| Spotify track plays a different/odd version | Audio is matched from a public source, not Spotify's stream | The matcher prefers exact-duration results and artist "Topic" channels; for obscure tracks/remixes a manual search may be needed. |
| Playlist/channel link rejected | `noplaylist` + single-video policy | Paste a link to a single video. |

### App

| Symptom | Cause | Fix |
| --- | --- | --- |
| “Can't reach the download server” on a real device | API URL still `http://10.0.2.2:8000` (emulator only) or backend not reachable | Set `EXPO_PUBLIC_API_URL` (`.env` for local, `eas.json` `env` for EAS) to `https://api.yourdomain.com`, rebuild. |
| Preview/release APK fails with cleartext HTTP error | Android blocks HTTP traffic in release builds | Serve the backend over HTTPS (Caddy/Nginx). Debug builds allow HTTP for local testing. |
| Share sheet doesn't list VidGrab | Using Expo Go, or APK built before the plugin change | Build a dev client/APK (`eas build -p android --profile preview`); the intent filter comes from the `expo-sharing` plugin at prebuild time. |
| Shared link opens app but nothing loads | Payload has no supported URL (image/file share or unsupported site) | Only YouTube/Facebook/TikTok links are handled; the app ignores other payloads. |
| “Gallery access needed” after download | Storage/media permission denied (or permanently denied), or running in Expo Go | In a dev build/APK tap **Open Settings** and allow Photos/media, then **Try saving again**. In Expo Go this is a platform limitation of the media-library module — the file is still saved inside the app. |
| Pause doesn't resume | Server/proxy stripped `Range` support or file expired | Our `/file` endpoint serves `206 Partial Content`; make sure your reverse proxy forwards the `Range` header (Nginx/Caddy do by default). Files older than `FILE_TTL_SECONDS` cannot resume — retry creates a fresh job. |
| Render deploy keeps restarting / `/info` returns Render 502 | Free instance has 0.1 CPU / 512 MB and the old setup ran Redis + Celery worker + beat + API + yt-dlp at once | `start-all.sh` now runs jobs as isolated subprocesses (`INLINE_JOBS=1`), caps malloc arenas and validates proxies one at a time; make sure the Render service uses Docker Command `/app/scripts/start-all.sh` and env `INLINE_JOBS=1` |
| `Unable to resolve "react-native-css-interop/jsx-runtime"` | pnpm strict hoisting hides NativeWind's runtime from `src/` | Already fixed by adding `react-native-css-interop@0.2.7` to dependencies. Keep it pinned to the version NativeWind uses. |
| Dark mode toggle has no effect | `darkMode` not set to `class` or `colorScheme.set` not called | Ensure `tailwind.config.js` has `darkMode: 'class'` and the toggle writes through `useThemeStore().setPreference` (which calls `colorScheme.set`). Restart Metro with `npx expo start -c` after config changes. |
| `expo-av` install fails / module not found | Removed in SDK 58 | Use `expo-video` for MP4 playback and `expo-audio` for MP3 playback, as done here. |
| EAS build has no EAS project id | Dynamic `app.config.js` blocks `eas init` from writing the id | Add the printed id as `EXPO_PUBLIC_EAS_PROJECT_ID` in `eas.json` `env` (or export it) — `app.config.js` copies it into `extra.eas.projectId`. |
| Fonts/icons flash or missing | Fonts not loaded before splash hides | Already handled in `src/app/_layout.tsx` via `useFonts` + `SplashScreen.hideAsync()`; keep the font keys aligned with `tailwind.config.js`. |

---

## 8. License / responsible use

Download only content you own or that is licensed for download, and respect each platform's Terms of Service and local copyright law. The backend deliberately restricts input to public YouTube, Facebook and TikTok URLs and enforces rate limits and file expiry.
