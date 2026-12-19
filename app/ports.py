from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Protocol, TypeVar

from app.domain.advancements import AdvancementDefinition
from app.domain.models import LeaderboardPage, ObjectiveInfo, Snapshot

T = TypeVar("T")


class MonumentaGateway(Protocol):
    async def list_objectives(self) -> tuple[ObjectiveInfo, ...]: ...

    async def get_leaderboard_page(
        self, objective: str, page: int, limit: int
    ) -> LeaderboardPage: ...

    async def get_advancement_definitions(
        self,
    ) -> tuple[AdvancementDefinition, ...]: ...

    async def get_player_advancements(self, player: str) -> Mapping[str, bool]: ...


class SnapshotStore(Protocol):
    async def get_current(self) -> Snapshot | None: ...

    async def load(self) -> Snapshot | None: ...

    async def write(self, snapshot: Snapshot) -> str: ...


class AsyncCache(Protocol):
    async def get_or_set(
        self,
        key: str,
        ttl_seconds: float,
        loader: Callable[[], Awaitable[T]],
    ) -> T: ...
