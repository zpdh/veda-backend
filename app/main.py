from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.cache import AsyncTTLCache
from app.core.config import Settings, get_settings, load_weight_config
from app.core.errors import (
    AppError,
    app_error_handler,
    http_exception_handler,
    unhandled_exception_handler,
    validation_error_handler,
)
from app.core.http import create_head_http_client, create_http_client
from app.core.logging import configure_logging
from app.core.middleware import RequestIDMiddleware, TimingMiddleware
from app.domain.weight import ObjectiveWeightConfig
from app.features.advancements.router import router as advancements_router
from app.features.leaderboards.router import router as leaderboards_router
from app.features.players.head_store import FilePlayerHeadStore
from app.features.players.router import router as players_router
from app.integrations.minecraft.head import PlayerHeadClient
from app.integrations.monumenta.client import MonumentaClient
from app.ports import (
    AsyncCache,
    MonumentaGateway,
    PlayerHeadProvider,
    PlayerHeadStore,
    SnapshotStore,
)
from app.snapshot.builder import build_snapshot
from app.snapshot.store import FileSnapshotStore

logger = logging.getLogger(__name__)

SNAPSHOT_WATCH_INTERVAL_SECONDS = 2.0


class HealthResponse(BaseModel):
    status: str


class SnapshotMeta(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    generated_at: str = Field(alias="generatedAt")
    objectives: int
    players: int


class MetaResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    snapshot: SnapshotMeta | None


async def _watch_snapshot_pointer(
    snapshot_store: SnapshotStore,
    interval: float = SNAPSHOT_WATCH_INTERVAL_SECONDS,
) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            await snapshot_store.get_current()
        except Exception:
            logger.warning("Snapshot pointer watcher failed.", exc_info=True)


async def _refresh_snapshot_once(
    gateway: MonumentaGateway,
    weight_config: Mapping[str, ObjectiveWeightConfig],
    snapshot_store: SnapshotStore,
) -> None:
    snapshot = await build_snapshot(gateway, weight_config)
    await snapshot_store.write(snapshot)
    logger.info(
        "In-process snapshot refresh: %d objectives, %d players.",
        len(snapshot.objectives),
        len(snapshot.players),
    )


async def _refresh_snapshot_loop(
    gateway: MonumentaGateway,
    weight_config: Mapping[str, ObjectiveWeightConfig],
    snapshot_store: SnapshotStore,
    interval_seconds: int,
) -> None:
    try:
        if await snapshot_store.get_current() is None:
            await _refresh_snapshot_once(gateway, weight_config, snapshot_store)
    except Exception:
        logger.exception("Initial in-process snapshot refresh failed.")
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            await _refresh_snapshot_once(gateway, weight_config, snapshot_store)
        except Exception:
            logger.exception("In-process snapshot refresh failed.")


def _load_weight_config_or_empty(
    settings: Settings,
) -> dict[str, ObjectiveWeightConfig]:
    try:
        return load_weight_config(settings.leaderboard_config_path)
    except (ValueError, TypeError) as exc:
        logger.warning(
            "Could not load leaderboard config from %s: %s",
            settings.leaderboard_config_path,
            exc,
        )
        return {}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    configure_logging(settings.log_level)

    gateway: MonumentaGateway | None = app.state.gateway
    http_client: httpx.AsyncClient | None = None
    if gateway is None:
        http_client = create_http_client(settings)
        gateway = MonumentaClient(http_client)

    existing_cache: AsyncCache | None = app.state.cache
    cache: AsyncCache = (
        existing_cache if existing_cache is not None else AsyncTTLCache()
    )

    head_provider: PlayerHeadProvider | None = app.state.head_provider
    head_http_client: httpx.AsyncClient | None = None
    if head_provider is None:
        head_http_client = create_head_http_client(settings)
        head_provider = PlayerHeadClient(
            head_http_client,
            base_url=settings.player_head_base_url,
        )

    head_store: PlayerHeadStore = app.state.head_store

    weight_config = _load_weight_config_or_empty(settings)

    snapshot_store: SnapshotStore | None = app.state.snapshot_store
    if snapshot_store is None:
        snapshot_store = FileSnapshotStore(
            settings.snapshot_dir,
            keep=settings.snapshot_keep,
        )

    app.state.http_client = http_client
    app.state.gateway = gateway
    app.state.cache = cache
    app.state.head_provider = head_provider
    app.state.head_store = head_store
    app.state.weight_config = weight_config
    app.state.snapshot_store = snapshot_store

    try:
        await snapshot_store.load()
    except Exception:
        logger.warning("Snapshot load failed at startup.", exc_info=True)

    background_tasks: list[asyncio.Task[None]] = [
        asyncio.create_task(_watch_snapshot_pointer(snapshot_store))
    ]
    if settings.snapshot_refresh_seconds > 0:
        background_tasks.append(
            asyncio.create_task(
                _refresh_snapshot_loop(
                    gateway,
                    weight_config,
                    snapshot_store,
                    settings.snapshot_refresh_seconds,
                )
            )
        )

    try:
        yield
    finally:
        for task in background_tasks:
            task.cancel()
        await asyncio.gather(*background_tasks, return_exceptions=True)
        if http_client is not None:
            await http_client.aclose()
        if head_http_client is not None:
            await head_http_client.aclose()


def create_app(
    settings: Settings | None = None,
    *,
    gateway: MonumentaGateway | None = None,
    cache: AsyncCache | None = None,
    snapshot_store: SnapshotStore | None = None,
    head_provider: PlayerHeadProvider | None = None,
    head_store: PlayerHeadStore | None = None,
) -> FastAPI:
    resolved_settings = settings or get_settings()
    app = FastAPI(title="Veda API", version="1.0.0", lifespan=lifespan)

    resolved_snapshot_store: SnapshotStore = (
        snapshot_store
        if snapshot_store is not None
        else FileSnapshotStore(
            resolved_settings.snapshot_dir,
            keep=resolved_settings.snapshot_keep,
        )
    )

    app.state.settings = resolved_settings
    app.state.gateway = gateway
    app.state.cache = cache
    app.state.head_provider = head_provider
    app.state.head_store = (
        head_store
        if head_store is not None
        else FilePlayerHeadStore(
            resolved_settings.player_head_cache_dir,
            max_files=resolved_settings.player_head_cache_max_files,
        )
    )
    app.state.http_client = None
    app.state.weight_config = _load_weight_config_or_empty(resolved_settings)
    app.state.snapshot_store = resolved_snapshot_store

    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

    app.add_middleware(TimingMiddleware)
    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list(),
        allow_methods=["GET"],
        allow_headers=["*"],
        allow_credentials=False,
    )

    @app.get("/api/v1/healthz", response_model=HealthResponse)
    async def healthz() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/api/v1/meta", response_model=MetaResponse)
    async def meta() -> MetaResponse:
        store: SnapshotStore | None = app.state.snapshot_store
        snapshot = await store.get_current() if store is not None else None
        if snapshot is None:
            return MetaResponse(snapshot=None)
        return MetaResponse(
            snapshot=SnapshotMeta(
                generatedAt=snapshot.generated_at,
                objectives=len(snapshot.objectives),
                players=len(snapshot.players),
            )
        )

    app.include_router(leaderboards_router)
    app.include_router(players_router)
    app.include_router(advancements_router)

    return app


app = create_app()
