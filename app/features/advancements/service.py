from __future__ import annotations

from collections.abc import Mapping

from app.core.config import (
    ADVANCEMENT_DEFINITIONS_TTL_SECONDS,
    ADVANCEMENT_TTL_SECONDS,
)
from app.domain.advancements import (
    AdvancementProgress,
    count_advancement_progress,
)
from app.ports import AsyncCache, MonumentaGateway

DEFINITIONS_CACHE_KEY = "advancements:definitions"


class AdvancementService:
    def __init__(
        self,
        *,
        gateway: MonumentaGateway,
        cache: AsyncCache,
    ) -> None:
        self._gateway = gateway
        self._cache = cache

    async def get_progress(self, player: str) -> AdvancementProgress:
        definitions = await self._cache.get_or_set(
            DEFINITIONS_CACHE_KEY,
            ADVANCEMENT_DEFINITIONS_TTL_SECONDS,
            self._gateway.get_advancement_definitions,
        )

        async def load_player() -> Mapping[str, bool]:
            return await self._gateway.get_player_advancements(player)

        player_done = await self._cache.get_or_set(
            f"advancements:player:{player.lower()}",
            ADVANCEMENT_TTL_SECONDS,
            load_player,
        )
        return count_advancement_progress(player, definitions, player_done)
