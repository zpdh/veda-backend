from __future__ import annotations

import asyncio
import logging

import httpx

from app.core.config import Settings, get_settings, load_weight_config
from app.core.http import create_http_client
from app.core.logging import configure_logging
from app.domain.models import Snapshot
from app.integrations.monumenta.client import MonumentaClient
from app.ports import MonumentaGateway, SnapshotStore
from app.snapshot.builder import build_snapshot
from app.snapshot.store import FileSnapshotStore

logger = logging.getLogger(__name__)


async def run_ingest(
    settings: Settings | None = None,
    *,
    gateway: MonumentaGateway | None = None,
    store: SnapshotStore | None = None,
) -> Snapshot:
    resolved_settings = settings or get_settings()
    weight_config = load_weight_config(resolved_settings.leaderboard_config_path)

    http_client: httpx.AsyncClient | None = None
    try:
        if gateway is None:
            http_client = create_http_client(resolved_settings)
            gateway = MonumentaClient(http_client)
        snapshot = await build_snapshot(gateway, weight_config)
    finally:
        if http_client is not None:
            await http_client.aclose()

    snapshot_store = (
        store
        if store is not None
        else FileSnapshotStore(
            resolved_settings.snapshot_dir,
            keep=resolved_settings.snapshot_keep,
        )
    )
    path = await snapshot_store.write(snapshot)
    logger.info(
        "Snapshot ingested: %d objectives, %d players, %d weight entries -> %s",
        len(snapshot.objectives),
        len(snapshot.players),
        len(snapshot.weight_leaderboard),
        path,
    )
    return snapshot


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        await run_ingest(settings)
    except Exception:
        logger.exception("Snapshot ingest failed.")
        raise


if __name__ == "__main__":
    asyncio.run(main())
