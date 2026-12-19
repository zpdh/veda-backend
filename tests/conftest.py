from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from app.core.config import Settings
from app.domain.advancements import AdvancementDefinition
from app.domain.models import LeaderboardPage, ObjectiveInfo

REPO_ROOT = Path(__file__).resolve().parents[1]


class FakeGateway:
    def __init__(self) -> None:
        self.objectives: tuple[ObjectiveInfo, ...] = ()
        self.pages: dict[tuple[str, int, int], LeaderboardPage] = {}
        self.definitions: tuple[AdvancementDefinition, ...] = ()
        self.player_advancements: dict[str, Mapping[str, bool]] = {}

    async def list_objectives(self) -> tuple[ObjectiveInfo, ...]:
        return self.objectives

    async def get_leaderboard_page(
        self, objective: str, page: int, limit: int
    ) -> LeaderboardPage:
        return self.pages[(objective, page, limit)]

    async def get_advancement_definitions(
        self,
    ) -> tuple[AdvancementDefinition, ...]:
        return self.definitions

    async def get_player_advancements(self, player: str) -> Mapping[str, bool]:
        return self.player_advancements[player]


@pytest.fixture
def fake_gateway() -> FakeGateway:
    return FakeGateway()


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        leaderboard_config_path=str(REPO_ROOT / "config" / "leaderboards.json")
    )
