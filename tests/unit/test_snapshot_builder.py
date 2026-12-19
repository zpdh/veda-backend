from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.config import load_weight_config
from app.domain.advancements import AdvancementDefinition
from app.domain.models import (
    LeaderboardPage,
    LeaderboardScore,
    ObjectiveInfo,
    PlayerEntry,
)
from app.domain.weight import (
    EntryRow,
    ObjectiveWeightConfig,
    calculate_weight_for_rows,
)
from app.snapshot.builder import build_snapshot

REPO_ROOT = Path(__file__).resolve().parents[2]


class RecordingGateway:
    def __init__(
        self,
        objectives: tuple[ObjectiveInfo, ...] = (),
        pages: dict[tuple[str, int, int], LeaderboardPage] | None = None,
        delay: float = 0.0,
    ) -> None:
        self._objectives = objectives
        self._pages = pages or {}
        self._delay = delay
        self.calls: list[tuple[str, int, int]] = []
        self.active = 0
        self.max_active = 0

    async def list_objectives(self) -> tuple[ObjectiveInfo, ...]:
        return self._objectives

    async def get_leaderboard_page(
        self, objective: str, page: int, limit: int
    ) -> LeaderboardPage:
        self.calls.append((objective, page, limit))
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if self._delay > 0:
                await asyncio.sleep(self._delay)
            else:
                await asyncio.sleep(0)
            return self._pages[(objective, page, limit)]
        finally:
            self.active -= 1

    async def get_advancement_definitions(
        self,
    ) -> tuple[AdvancementDefinition, ...]:
        return ()

    async def get_player_advancements(self, player: str) -> Mapping[str, bool]:
        return {}


def _page(
    objective: str,
    page: int,
    total: int,
    scores: list[LeaderboardScore],
    *,
    display_name: str | None = None,
    category: str = "Category",
) -> LeaderboardPage:
    return LeaderboardPage(
        objective=objective,
        display_name=display_name or objective,
        category=category,
        page=page,
        limit=100,
        total=total,
        scores=tuple(scores),
    )


async def test_build_snapshot_fetches_all_pages_and_preserves_order() -> None:
    objectives = (
        ObjectiveInfo("Multi", "Multi Display", "Category"),
        ObjectiveInfo("Small", "Small Display", "Category"),
    )
    pages = {
        ("Multi", 1, 100): _page(
            "Multi",
            1,
            205,
            [
                LeaderboardScore("Alice", 500, 1),
                LeaderboardScore("Bob", 400, 2),
            ],
            display_name="Multi Display",
        ),
        ("Multi", 2, 100): _page(
            "Multi",
            2,
            205,
            [LeaderboardScore("Carol", 300, 101)],
            display_name="Multi Display",
        ),
        ("Multi", 3, 100): _page(
            "Multi",
            3,
            205,
            [LeaderboardScore("Dave", 200, 201)],
            display_name="Multi Display",
        ),
        ("Small", 1, 100): _page(
            "Small",
            1,
            50,
            [LeaderboardScore("Eve", 10, 1)],
            display_name="Small Display",
        ),
    }
    gateway = RecordingGateway(objectives, pages)
    snapshot = await build_snapshot(
        gateway,
        {},
        now=datetime(2026, 12, 18, 12, 0, 0, tzinfo=UTC),
    )

    assert snapshot.generated_at == "2026-12-18T12:00:00+00:00"
    assert [objective.objective for objective in snapshot.objectives] == [
        "Multi",
        "Small",
    ]
    multi = snapshot.objectives[0]
    assert multi.total == 205
    assert multi.display_name == "Multi Display"
    assert multi.category == "Category"
    assert multi.weighted is False
    assert [entry.rank for entry in multi.entries] == [1, 2, 101, 201]
    assert [entry.name for entry in multi.entries] == [
        "Alice",
        "Bob",
        "Carol",
        "Dave",
    ]
    small = snapshot.objectives[1]
    assert small.total == 50
    assert small.entries == (LeaderboardScore("Eve", 10, 1),)
    assert sorted(gateway.calls) == [
        ("Multi", 1, 100),
        ("Multi", 2, 100),
        ("Multi", 3, 100),
        ("Small", 1, 100),
    ]
    assert all(limit == 100 for _, _, limit in gateway.calls)


async def test_build_snapshot_bounds_concurrency() -> None:
    objectives = tuple(
        ObjectiveInfo(f"Obj{index:02d}", f"Obj{index:02d}", "Category")
        for index in range(20)
    )
    pages = {
        (info.objective, 1, 100): _page(
            info.objective,
            1,
            1,
            [LeaderboardScore(f"Player{index}", 1, 1)],
        )
        for index, info in enumerate(objectives)
    }
    gateway = RecordingGateway(objectives, pages, delay=0.01)
    await build_snapshot(gateway, {})

    assert len(gateway.calls) == 20
    assert gateway.max_active <= 8
    assert gateway.max_active > 1
    assert all(limit == 100 for _, _, limit in gateway.calls)


async def test_weighted_objective_golden_weight() -> None:
    objectives = (ObjectiveInfo("Zenith", "Zenith", "Category"),)
    pages = {
        ("Zenith", 1, 100): _page(
            "Zenith",
            1,
            1,
            [LeaderboardScore("Alice", 500, 1)],
        )
    }
    config = {"Zenith": ObjectiveWeightConfig("Zenith", 15, 4)}
    snapshot = await build_snapshot(
        RecordingGateway(objectives, pages),
        config,
    )

    assert snapshot.objectives[0].weighted is True
    assert len(snapshot.weight_leaderboard) == 1
    entry = snapshot.weight_leaderboard[0]
    assert entry.rank == 1
    assert entry.player == "Alice"
    assert entry.weight == pytest.approx(1291.9988081494862, rel=1e-9, abs=1e-9)

    profile = snapshot.players["alice"]
    assert profile.player == "Alice"
    assert profile.weight == pytest.approx(
        1291.9988081494862, rel=1e-9, abs=1e-9
    )
    assert profile.weight_rank == 1
    assert profile.total_entries == 1
    assert profile.entries == (
        PlayerEntry(
            objective="Zenith",
            display_name="Zenith",
            category="Category",
            score=500,
            rank=1,
            total=1,
            weighted=True,
        ),
    )


async def test_unweighted_objective_excluded_from_weight_but_indexed() -> None:
    objectives = (
        ObjectiveInfo("Zenith", "Zenith", "Combat"),
        ObjectiveInfo("Mystery", "Mystery", "Other"),
    )
    pages = {
        ("Zenith", 1, 100): _page(
            "Zenith",
            1,
            2,
            [
                LeaderboardScore("Alice", 500, 1),
                LeaderboardScore("Bob", 100, 2),
            ],
            category="Combat",
        ),
        ("Mystery", 1, 100): _page(
            "Mystery",
            1,
            2,
            [
                LeaderboardScore("Alice", 1000, 1),
                LeaderboardScore("Carol", 50, 1),
            ],
            category="Other",
        ),
    }
    config = {"Zenith": ObjectiveWeightConfig("Zenith", 15, 4)}
    snapshot = await build_snapshot(
        RecordingGateway(objectives, pages),
        config,
    )

    assert [objective.weighted for objective in snapshot.objectives] == [True, False]
    assert [entry.player for entry in snapshot.weight_leaderboard] == [
        "Alice",
        "Bob",
        "Carol",
    ]
    assert [entry.rank for entry in snapshot.weight_leaderboard] == [1, 2, 3]
    weights = {
        entry.player: entry.weight for entry in snapshot.weight_leaderboard
    }
    assert weights["Carol"] == 0.0
    assert weights["Alice"] == pytest.approx(
        calculate_weight_for_rows([EntryRow(1, 500, 15, 4)]),
        rel=1e-9,
    )
    assert weights["Bob"] == pytest.approx(
        calculate_weight_for_rows([EntryRow(2, 100, 15, 4)]),
        rel=1e-9,
    )
    assert weights["Alice"] > weights["Bob"] > weights["Carol"]

    alice = snapshot.players["alice"]
    assert alice.total_entries == 2
    assert alice.weight_rank == 1
    # rank tie (both rank 1) sorts by objective id
    assert [entry.objective for entry in alice.entries] == ["Mystery", "Zenith"]
    assert [entry.weighted for entry in alice.entries] == [False, True]
    assert [entry.total for entry in alice.entries] == [2, 2]
    assert [entry.score for entry in alice.entries] == [1000, 500]

    carol = snapshot.players["carol"]
    assert carol.weight == 0.0
    assert carol.weight_rank == 3
    assert carol.total_entries == 1
    assert carol.entries[0].weighted is False
    assert snapshot.players["bob"].entries[0].weighted is True


async def test_case_variant_players_grouped_and_combined_weight() -> None:
    objectives = (
        ObjectiveInfo("Alpha", "Alpha", "Category"),
        ObjectiveInfo("Beta", "Beta", "Category"),
    )
    pages = {
        ("Alpha", 1, 100): _page(
            "Alpha",
            1,
            2,
            [
                LeaderboardScore("Moagle", 100, 1),
                LeaderboardScore("Other", 10, 2),
            ],
        ),
        ("Beta", 1, 100): _page(
            "Beta",
            1,
            1,
            [LeaderboardScore("moagle", 50, 2)],
        ),
    }
    config = {
        "Alpha": ObjectiveWeightConfig("Alpha", 15, 4),
        "Beta": ObjectiveWeightConfig("Beta", 4, 4),
    }
    snapshot = await build_snapshot(
        RecordingGateway(objectives, pages),
        config,
    )

    assert list(snapshot.players.keys()) == ["moagle", "other"]
    moagle = snapshot.players["moagle"]
    assert moagle.player == "Moagle"
    assert moagle.total_entries == 2
    assert [entry.objective for entry in moagle.entries] == ["Alpha", "Beta"]
    assert [entry.rank for entry in moagle.entries] == [1, 2]
    expected = calculate_weight_for_rows(
        [EntryRow(1, 100, 15, 4), EntryRow(2, 50, 4, 4)]
    )
    assert moagle.weight == pytest.approx(expected, rel=1e-9)
    assert moagle.weight_rank == 1
    assert [entry.player for entry in snapshot.weight_leaderboard] == [
        "Moagle",
        "Other",
    ]
    assert snapshot.weight_leaderboard[0].weight == pytest.approx(
        expected, rel=1e-9
    )


async def test_repo_config_marks_only_configured_objectives_weighted() -> None:
    config = load_weight_config(REPO_ROOT / "config" / "leaderboards.json")
    assert len(config) == 11

    objectives = (
        ObjectiveInfo("Zenith", "Zenith", "Combat"),
        ObjectiveInfo("NotConfigured", "NotConfigured", "Other"),
    )
    pages = {
        ("Zenith", 1, 100): _page(
            "Zenith",
            1,
            1,
            [LeaderboardScore("Alice", 500, 1)],
        ),
        ("NotConfigured", 1, 100): _page(
            "NotConfigured",
            1,
            1,
            [LeaderboardScore("Bob", 10, 1)],
        ),
    }
    snapshot = await build_snapshot(
        RecordingGateway(objectives, pages),
        config,
    )

    assert [objective.weighted for objective in snapshot.objectives] == [
        True,
        False,
    ]
    assert snapshot.players["alice"].weight > 0.0
    assert snapshot.players["bob"].weight == 0.0
    assert snapshot.players["bob"].weight_rank == 2
