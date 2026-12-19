from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.core.errors import internal_error
from app.features.players.schemas import (
    PlayerProfileResponse,
    PlayerSearchResponse,
    player_profile_response,
    player_search_response,
)
from app.features.players.service import PlayerService
from app.ports import SnapshotStore

router = APIRouter(prefix="/api/v1/players", tags=["players"])


def _get_service(request: Request) -> PlayerService:
    snapshot_store: SnapshotStore | None = request.app.state.snapshot_store
    if snapshot_store is None:
        raise internal_error("Application services are not initialized.")
    return PlayerService(snapshot_store=snapshot_store)


@router.get("", response_model=PlayerSearchResponse)
async def search_players(
    service: Annotated[PlayerService, Depends(_get_service)],
    q: Annotated[str, Query()] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PlayerSearchResponse:
    players = await service.search_players(q, limit)
    return player_search_response(players)


@router.get("/{player}", response_model=PlayerProfileResponse)
async def get_player(
    player: str,
    service: Annotated[PlayerService, Depends(_get_service)],
) -> PlayerProfileResponse:
    profile = await service.get_profile(player)
    return player_profile_response(profile)
