from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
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
from app.core.http import create_http_client
from app.core.logging import configure_logging
from app.core.middleware import RequestIDMiddleware, TimingMiddleware
from app.domain.weight import ObjectiveWeightConfig
from app.integrations.monumenta.client import MonumentaClient
from app.ports import AsyncCache, MonumentaGateway

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    status: str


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

    weight_config: dict[str, ObjectiveWeightConfig]
    try:
        weight_config = load_weight_config(settings.leaderboard_config_path)
    except ValueError as exc:
        logger.warning(
            "Could not load leaderboard config from %s: %s",
            settings.leaderboard_config_path,
            exc,
        )
        weight_config = {}

    app.state.http_client = http_client
    app.state.gateway = gateway
    app.state.cache = cache
    app.state.weight_config = weight_config

    try:
        yield
    finally:
        if http_client is not None:
            await http_client.aclose()


def create_app(
    settings: Settings | None = None,
    *,
    gateway: MonumentaGateway | None = None,
    cache: AsyncCache | None = None,
) -> FastAPI:
    resolved_settings = settings or get_settings()
    app = FastAPI(title="Veda API", version="1.0.0", lifespan=lifespan)

    app.state.settings = resolved_settings
    app.state.gateway = gateway
    app.state.cache = cache
    app.state.http_client = None
    app.state.weight_config = {}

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

    return app


app = create_app()
