from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from app.domain.models import (
    LeaderboardPage,
    LeaderboardScore,
    PlayerEntry,
    PlayerProfile,
    Snapshot,
    SnapshotObjective,
    WeightEntry,
)
from app.domain.weight import (
    EntryRow,
    ObjectiveWeightConfig,
    calculate_weight_for_rows,
)
from app.ports import MonumentaGateway

PAGE_LIMIT = 100
DEFAULT_CONCURRENCY = 8


@dataclass(frozen=True, slots=True)
class _ObjectiveData:
    objective: str
    display_name: str
    category: str
    total: int
    entries: tuple[LeaderboardScore, ...]


async def _fetch_page(
    gateway: MonumentaGateway,
    semaphore: asyncio.Semaphore,
    objective: str,
    page: int,
) -> LeaderboardPage:
    async with semaphore:
        return await gateway.get_leaderboard_page(objective, page, PAGE_LIMIT)


async def _fetch_remaining_pages(
    gateway: MonumentaGateway,
    semaphore: asyncio.Semaphore,
    objective: str,
    total: int,
) -> tuple[LeaderboardPage, ...]:
    page_count = (total + PAGE_LIMIT - 1) // PAGE_LIMIT
    if page_count <= 1:
        return ()
    pages = await asyncio.gather(
        *(
            _fetch_page(gateway, semaphore, objective, page)
            for page in range(2, page_count + 1)
        )
    )
    return tuple(pages)


async def build_snapshot(
    gateway: MonumentaGateway,
    weight_config: Mapping[str, ObjectiveWeightConfig],
    *,
    concurrency: int = DEFAULT_CONCURRENCY,
    now: datetime | None = None,
) -> Snapshot:
    """Fetch every objective and assemble an immutable Veda snapshot."""
    objectives = await gateway.list_objectives()
    semaphore = asyncio.Semaphore(max(1, concurrency))

    first_pages = await asyncio.gather(
        *(
            _fetch_page(gateway, semaphore, info.objective, 1)
            for info in objectives
        )
    )
    remaining_pages = await asyncio.gather(
        *(
            _fetch_remaining_pages(
                gateway,
                semaphore,
                info.objective,
                first_page.total,
            )
            for info, first_page in zip(objectives, first_pages, strict=True)
        )
    )

    objective_data: list[_ObjectiveData] = []
    for info, first_page, rest in zip(
        objectives, first_pages, remaining_pages, strict=True
    ):
        scores: list[LeaderboardScore] = list(first_page.scores)
        for page in rest:
            scores.extend(page.scores)
        objective_data.append(
            _ObjectiveData(
                objective=info.objective,
                display_name=info.display_name,
                category=info.category,
                total=first_page.total,
                entries=tuple(scores),
            )
        )

    generated = now if now is not None else datetime.now(UTC)
    if generated.tzinfo is None:
        generated = generated.replace(tzinfo=UTC)

    return _assemble_snapshot(
        objective_data,
        weight_config,
        generated_at=generated.isoformat(),
    )


def _assemble_snapshot(
    objective_data: Sequence[_ObjectiveData],
    weight_config: Mapping[str, ObjectiveWeightConfig],
    *,
    generated_at: str,
) -> Snapshot:
    canonical_names: dict[str, str] = {}
    player_entries: dict[str, list[PlayerEntry]] = {}
    player_weight_rows: dict[str, list[EntryRow]] = {}

    # Iterate in a deterministic order (objective id, then rank) so the
    # canonical display name for case-variant players is stable.
    for data in sorted(objective_data, key=lambda item: item.objective):
        cfg = weight_config.get(data.objective)
        weighted = cfg is not None
        seen_players: set[str] = set()
        for score in sorted(data.entries, key=lambda item: item.rank):
            key = score.name.lower()
            if key not in canonical_names:
                canonical_names[key] = score.name
                player_entries[key] = []
                player_weight_rows[key] = []
            if key in seen_players:
                continue
            seen_players.add(key)
            player_entries[key].append(
                PlayerEntry(
                    objective=data.objective,
                    display_name=data.display_name,
                    category=data.category,
                    score=score.score,
                    rank=score.rank,
                    total=data.total,
                    weighted=weighted,
                )
            )
            if cfg is not None:
                player_weight_rows[key].append(
                    EntryRow(
                        rank=score.rank,
                        value=score.score,
                        estimated_time_per_completion_minutes=(
                            cfg.estimated_time_per_completion_minutes
                        ),
                        group_size=cfg.group_size,
                    )
                )

    weights: dict[str, float] = {
        key: calculate_weight_for_rows(rows)
        for key, rows in player_weight_rows.items()
    }

    ordered_keys = sorted(
        canonical_names,
        key=lambda key: (-weights[key], canonical_names[key]),
    )
    weight_leaderboard = tuple(
        WeightEntry(
            rank=rank,
            player=canonical_names[key],
            weight=weights[key],
        )
        for rank, key in enumerate(ordered_keys, start=1)
    )
    weight_ranks = {
        key: rank for rank, key in enumerate(ordered_keys, start=1)
    }

    players: dict[str, PlayerProfile] = {}
    for key in sorted(canonical_names):
        entries = tuple(
            sorted(
                player_entries[key],
                key=lambda entry: (entry.rank, entry.objective),
            )
        )
        players[key] = PlayerProfile(
            player=canonical_names[key],
            weight=weights[key],
            weight_rank=weight_ranks[key],
            total_entries=len(entries),
            entries=entries,
        )

    snapshot_objectives = tuple(
        SnapshotObjective(
            objective=data.objective,
            display_name=data.display_name,
            category=data.category,
            weighted=data.objective in weight_config,
            total=data.total,
            entries=data.entries,
        )
        for data in objective_data
    )

    return Snapshot(
        generated_at=generated_at,
        objectives=snapshot_objectives,
        weight_leaderboard=weight_leaderboard,
        players=players,
    )
