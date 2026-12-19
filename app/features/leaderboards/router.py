from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.core.errors import internal_error
from app.domain.weight import ObjectiveWeightConfig
from app.features.leaderboards.schemas import (
    LeaderboardPageResponse,
    ObjectivesResponse,
    WeightLeaderboardResponse,
    leaderboard_page_response,
    objectives_response,
    weight_leaderboard_response,
)
from app.features.leaderboards.service import LeaderboardService
from app.ports import AsyncCache, MonumentaGateway, SnapshotStore

router = APIRouter(prefix="/api/v1/leaderboards", tags=["leaderboards"])


def _get_service(request: Request) -> LeaderboardService:
    state = request.app.state
    gateway: MonumentaGateway | None = state.gateway
    cache: AsyncCache | None = state.cache
    snapshot_store: SnapshotStore | None = state.snapshot_store
    if gateway is None or cache is None or snapshot_store is None:
        raise internal_error("Application services are not initialized.")
    weight_config: Mapping[str, ObjectiveWeightConfig] = state.weight_config
    return LeaderboardService(
        gateway=gateway,
        cache=cache,
        snapshot_store=snapshot_store,
        weight_config=weight_config,
    )


@router.get("", response_model=ObjectivesResponse)
async def list_objectives(
    service: Annotated[LeaderboardService, Depends(_get_service)],
) -> ObjectivesResponse:
    objectives = await service.list_objectives()
    return objectives_response(objectives)


@router.get("/weight", response_model=WeightLeaderboardResponse)
async def get_weight_leaderboard(
    service: Annotated[LeaderboardService, Depends(_get_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> WeightLeaderboardResponse:
    generated_at, total, entries = await service.get_weight_leaderboard(
        page, limit
    )
    return weight_leaderboard_response(
        generated_at, page, limit, total, entries
    )


@router.get("/{objective}", response_model=LeaderboardPageResponse)
async def get_leaderboard_page(
    objective: str,
    service: Annotated[LeaderboardService, Depends(_get_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> LeaderboardPageResponse:
    result = await service.get_leaderboard_page(objective, page, limit)
    return leaderboard_page_response(result)
