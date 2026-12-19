from __future__ import annotations

from app.core.errors import player_not_found, snapshot_unavailable
from app.domain.models import PlayerProfile
from app.ports import SnapshotStore


class PlayerService:
    def __init__(self, *, snapshot_store: SnapshotStore) -> None:
        self._snapshot_store = snapshot_store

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
