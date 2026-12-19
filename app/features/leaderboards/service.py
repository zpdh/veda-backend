from __future__ import annotations

from collections.abc import Mapping

from app.core.config import LEADERBOARD_PAGE_TTL_SECONDS, OBJECTIVES_TTL_SECONDS
from app.core.errors import snapshot_unavailable
from app.domain.models import (
    LeaderboardPage,
    ObjectiveSummary,
    WeightEntry,
)
from app.domain.weight import ObjectiveWeightConfig
from app.ports import AsyncCache, MonumentaGateway, SnapshotStore

OBJECTIVES_CACHE_KEY = "objectives"


class LeaderboardService:
    def __init__(
        self,
        *,
        gateway: MonumentaGateway,
        cache: AsyncCache,
        snapshot_store: SnapshotStore,
        weight_config: Mapping[str, ObjectiveWeightConfig],
    ) -> None:
        self._gateway = gateway
        self._cache = cache
        self._snapshot_store = snapshot_store
        self._weight_config = weight_config

    async def list_objectives(self) -> tuple[ObjectiveSummary, ...]:
        snapshot = await self._snapshot_store.get_current()
        if snapshot is not None:
            return tuple(
                ObjectiveSummary(
                    objective=objective.objective,
                    display_name=objective.display_name,
                    category=objective.category,
                    weighted=objective.weighted,
                )
                for objective in snapshot.objectives
            )

        objectives = await self._cache.get_or_set(
            OBJECTIVES_CACHE_KEY,
            OBJECTIVES_TTL_SECONDS,
            self._gateway.list_objectives,
        )
        return tuple(
            ObjectiveSummary(
                objective=objective.objective,
                display_name=objective.display_name,
                category=objective.category,
                weighted=objective.objective in self._weight_config,
            )
            for objective in objectives
        )

    async def get_weight_leaderboard(
        self,
        page: int = 1,
        limit: int = 100,
    ) -> tuple[str, int, tuple[WeightEntry, ...]]:
        snapshot = await self._snapshot_store.get_current()
        if snapshot is None:
            raise snapshot_unavailable()
        total = len(snapshot.weight_leaderboard)
        start = (page - 1) * limit
        return (
            snapshot.generated_at,
            total,
            snapshot.weight_leaderboard[start : start + limit],
        )

    async def get_leaderboard_page(
        self,
        objective: str,
        page: int,
        limit: int,
    ) -> LeaderboardPage:
        snapshot = await self._snapshot_store.get_current()
        if snapshot is not None:
            for item in snapshot.objectives:
                if item.objective == objective:
                    start = (page - 1) * limit
                    return LeaderboardPage(
                        objective=item.objective,
                        display_name=item.display_name,
                        category=item.category,
                        page=page,
                        limit=limit,
                        total=item.total,
                        scores=item.entries[start : start + limit],
                    )

        async def load() -> LeaderboardPage:
            return await self._gateway.get_leaderboard_page(
                objective, page, limit
            )

        cache_key = f"leaderboard:{objective}:{page}:{limit}"
        return await self._cache.get_or_set(
            cache_key,
            LEADERBOARD_PAGE_TTL_SECONDS,
            load,
        )
