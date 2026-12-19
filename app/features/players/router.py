from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.config import PLAYER_HEAD_TTL_SECONDS
from app.core.errors import internal_error
from app.features.players.schemas import (
    PlayerProfileResponse,
    PlayerSearchResponse,
    player_profile_response,
    player_search_response,
)
from app.features.players.service import PlayerService
from app.ports import (
    AsyncCache,
    PlayerHeadProvider,
    PlayerHeadStore,
    SnapshotStore,
)

router = APIRouter(prefix="/api/v1/players", tags=["players"])


def _get_service(request: Request) -> PlayerService:
    state = request.app.state
    snapshot_store: SnapshotStore | None = state.snapshot_store
    cache: AsyncCache | None = state.cache
    head_provider: PlayerHeadProvider | None = state.head_provider
    head_store: PlayerHeadStore | None = state.head_store
    if snapshot_store is None or cache is None:
        raise internal_error("Application services are not initialized.")
    return PlayerService(
        snapshot_store=snapshot_store,
        cache=cache,
        head_provider=head_provider,
        head_store=head_store,
    )


@router.get("", response_model=PlayerSearchResponse)
async def search_players(
    service: Annotated[PlayerService, Depends(_get_service)],
    q: Annotated[str, Query()] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PlayerSearchResponse:
    players = await service.search_players(q, limit)
    return player_search_response(players)


@router.get("/{player}/head")
async def get_player_head(
    player: str,
    service: Annotated[PlayerService, Depends(_get_service)],
) -> Response:
    image = await service.get_player_head(player)
    return Response(
        content=image,
        media_type="image/png",
        headers={
            "Cache-Control": f"public, max-age={PLAYER_HEAD_TTL_SECONDS}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{player}", response_model=PlayerProfileResponse)
async def get_player(
    player: str,
    service: Annotated[PlayerService, Depends(_get_service)],
) -> PlayerProfileResponse:
    profile = await service.get_profile(player)
    return player_profile_response(profile)
