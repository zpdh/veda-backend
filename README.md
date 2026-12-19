# Veda Backend

FastAPI BFF over the official Monumenta API (`https://api.playmonumenta.com`).
It proxies leaderboard and advancement data through a pooled HTTP client with
an in-process async TTL cache (single-flight, stale-if-error) and serves
snapshot-backed weight/player endpoints from an immutable snapshot file.

No database, Redis, or auth is required. Secrets are not needed.

## Environment variables

| Variable | Default | Description |
| --- | --- | --- |
| `MONUMENTA_API_URL` | `https://api.playmonumenta.com` | Upstream Monumenta API base URL |
| `PLAYER_HEAD_BASE_URL` | `https://minotar.net` | Player head render provider base URL |
| `PLAYER_HEAD_CACHE_DIR` | `data/heads` | Disk cache directory for player heads |
| `PLAYER_HEAD_CACHE_MAX_FILES` | `5000` | Maximum cached head files before pruning oldest |
| `CORS_ORIGINS` | `*` | Comma-separated allowed origins, or `*` for all |
| `SNAPSHOT_DIR` | `data/snapshots` | Directory for snapshot files |
| `SNAPSHOT_REFRESH_SECONDS` | `0` | In-process snapshot refresh interval (0 disables) |
| `SNAPSHOT_KEEP` | `3` | Number of snapshot files to retain |
| `LOG_LEVEL` | `INFO` | Logging level |
| `LEADERBOARD_CONFIG_PATH` | `config/leaderboards.json` | Weight config file path |

Copy `.env.example` to `.env` to override defaults locally.

## Run

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Health check: `GET /api/v1/healthz` returns `{"status": "ok"}`.

## API endpoints

All endpoints are under `/api/v1` and return camelCase JSON. Errors use the
envelope `{"errorCode", "message", "details"}`.

| Method | Path | Source | Description |
| --- | --- | --- | --- |
| GET | `/leaderboards` | snapshot or live cache | List objectives with `weighted` flag |
| GET | `/leaderboards/weight` | snapshot | Veda weight leaderboard (`generatedAt`, rounded weights) |
| GET | `/leaderboards/{objective}?page=&limit=` | live cache | Paginated objective leaderboard (limit 1–100) |
| GET | `/players?q=&limit=` | snapshot | Case-insensitive player prefix search (limit 1–100) |
| GET | `/players/{player}` | snapshot | Player weight, rank and objective entries |
| GET | `/players/{player}/head` | disk + in-memory cache | 64×64 PNG head render from minotar.net |
| GET | `/players/{player}/achievements` | live cache | Advancement completion progress (`completed`/`total`) |
| GET | `/meta` | snapshot | Snapshot metadata or `null` |
| GET | `/healthz` | — | Liveness |

Snapshot-backed endpoints return `503 ERR_SNAPSHOT_UNAVAILABLE` when no
snapshot is loaded. Player heads are cached in memory (6 h) and on disk,
fall back to a stale disk entry when the provider fails, and return
`429 ERR_RATE_LIMITED` with a `Retry-After` header while the provider is
cooling down after an upstream rate limit. Provider 404s are negatively
cached for 10 minutes.

## Test, lint, typecheck

```bash
pytest -q
ruff check .
basedpyright app tests
```

## Snapshot ingest

Run the ingest job from the repository root:

```bash
python -m app.jobs.ingest
```

It fetches `/leaderboards` and every objective's pages (`limit=100`, bounded
concurrency 8), computes Veda weight from `config/leaderboards.json`, and
atomically writes `snapshot-<timestamp>.json.gz` into `SNAPSHOT_DIR` (default
`data/snapshots`). The `latest` pointer file is updated atomically and only the
newest `SNAPSHOT_KEEP` snapshot files are retained.

The API loads the `latest` snapshot at startup and hot-reloads it whenever the
pointer changes. Set `SNAPSHOT_REFRESH_SECONDS` to a positive number to also run
the ingest in-process on that interval (external cron is the recommended
default; the in-process loop builds immediately when no snapshot exists yet).
Without a snapshot, `/api/v1/meta` reports `{"snapshot": null}` and
proxy routes continue to work.

## Deployment

`render.yaml` describes a single Render free-tier web service. The container
filesystem is ephemeral, so on boot (including after a free-tier spin-down)
the in-process refresh builds a fresh snapshot immediately because none is
present yet, and refreshes it every 6 hours (`SNAPSHOT_REFRESH_SECONDS=21600`).
Set `CORS_ORIGINS` to the frontend origin when the frontend calls the backend
directly. The Docker image is stateless apart from `/app/data`, so any container
host with a volume or an external cron running `python -m app.jobs.ingest`
works as well.

Relevant environment variables: `SNAPSHOT_DIR`, `SNAPSHOT_KEEP`,
`SNAPSHOT_REFRESH_SECONDS`, `LEADERBOARD_CONFIG_PATH`, `MONUMENTA_API_URL`,
`LOG_LEVEL`.
