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
default). Without a snapshot, `/api/v1/meta` reports `{"snapshot": null}` and
proxy routes continue to work.

Relevant environment variables: `SNAPSHOT_DIR`, `SNAPSHOT_KEEP`,
`SNAPSHOT_REFRESH_SECONDS`, `LEADERBOARD_CONFIG_PATH`, `MONUMENTA_API_URL`,
`LOG_LEVEL`.
