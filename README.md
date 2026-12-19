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

The snapshot ingest job entrypoint (`python -m app.jobs.ingest`) will be added
by the snapshot slice.
