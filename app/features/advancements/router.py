from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.errors import internal_error
from app.features.advancements.schemas import (
    AdvancementProgressResponse,
    advancement_progress_response,
)
from app.features.advancements.service import AdvancementService
from app.ports import AsyncCache, MonumentaGateway

router = APIRouter(prefix="/api/v1/players", tags=["advancements"])


def _get_service(request: Request) -> AdvancementService:
    state = request.app.state
    gateway: MonumentaGateway | None = state.gateway
    cache: AsyncCache | None = state.cache
    if gateway is None or cache is None:
        raise internal_error("Application services are not initialized.")
    return AdvancementService(gateway=gateway, cache=cache)


@router.get(
    "/{player}/achievements",
    response_model=AdvancementProgressResponse,
)
async def get_player_achievements(
    player: str,
    service: Annotated[AdvancementService, Depends(_get_service)],
) -> AdvancementProgressResponse:
    progress = await service.get_progress(player)
    return advancement_progress_response(progress)
