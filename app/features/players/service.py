from __future__ import annotations

from app.core.config import PLAYER_HEAD_TTL_SECONDS
from app.core.errors import internal_error, player_not_found, snapshot_unavailable
from app.domain.models import PlayerProfile
from app.ports import (
    AsyncCache,
    PlayerHeadProvider,
    PlayerHeadStore,
    SnapshotStore,
)


class PlayerService:
    def __init__(
        self,
        *,
        snapshot_store: SnapshotStore,
        cache: AsyncCache,
        head_provider: PlayerHeadProvider | None = None,
        head_store: PlayerHeadStore | None = None,
    ) -> None:
        self._snapshot_store = snapshot_store
        self._cache = cache
        self._head_provider = head_provider
        self._head_store = head_store

    async def search_players(
        self,
        query: str,
        limit: int,
    ) -> tuple[str, ...]:
        snapshot = await self._snapshot_store.get_current()
        if snapshot is None:
            raise snapshot_unavailable()
        prefix = query.lower()
        matches = [
            profile.player
            for key, profile in sorted(snapshot.players.items())
            if key.startswith(prefix)
        ]
        return tuple(matches[:limit])

    async def get_profile(self, player: str) -> PlayerProfile:
        snapshot = await self._snapshot_store.get_current()
        if snapshot is None:
            raise snapshot_unavailable()
        profile = snapshot.players.get(player.lower())
        if profile is None:
            raise player_not_found(
                f"Player '{player}' not found.",
                {"player": player},
            )
        entries = tuple(
            sorted(
                profile.entries,
                key=lambda entry: (entry.rank, entry.objective),
            )
        )
        return PlayerProfile(
            player=profile.player,
            weight=profile.weight,
            weight_rank=profile.weight_rank,
            total_entries=len(entries),
            entries=entries,
        )

    async def get_player_head(self, player: str) -> bytes:
        head_provider = self._head_provider
        if head_provider is None:
            raise internal_error("Player head provider is not configured.")
        snapshot = await self._snapshot_store.get_current()
        if snapshot is None:
            raise snapshot_unavailable()
        profile = snapshot.players.get(player.lower())
        if profile is None:
            raise player_not_found(
                f"Player '{player}' not found.",
                {"player": player},
            )
        cache_key = f"player-head:{profile.player.lower()}"
        head_store = self._head_store

        async def load() -> bytes:
            if head_store is not None:
                fresh = await head_store.get(
                    cache_key,
                    max_age_seconds=PLAYER_HEAD_TTL_SECONDS,
                )
                if fresh is not None:
                    return fresh
            image = await head_provider.get_head(profile.player)
            if head_store is not None:
                await head_store.set(cache_key, image)
            return image

        try:
            return await self._cache.get_or_set(
                cache_key,
                PLAYER_HEAD_TTL_SECONDS,
                load,
            )
        except Exception:
            if head_store is not None:
                stale = await head_store.get(cache_key)
                if stale is not None:
                    return stale
            raise
