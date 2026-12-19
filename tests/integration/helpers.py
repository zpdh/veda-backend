from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI

from app.core.config import Settings
from app.core.errors import not_found, player_not_found
from app.domain.advancements import AdvancementDefinition
from app.domain.models import LeaderboardPage, ObjectiveInfo

REPO_ROOT = Path(__file__).resolve().parents[2]


async def no_sleep(_seconds: float) -> None:
    return None


@asynccontextmanager
async def client_for(
    app: FastAPI,
    *,
    raise_app_exceptions: bool = True,
) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(
        app=app,
        raise_app_exceptions=raise_app_exceptions,
    )
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        yield client


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        leaderboard_config_path=str(REPO_ROOT / "config" / "leaderboards.json"),
        snapshot_dir=str(tmp_path),
        player_head_cache_dir=str(tmp_path / "heads"),
    )


def assert_error_envelope(
    body: Mapping[str, object],
    error_code: str,
) -> None:
    assert set(body.keys()) == {"errorCode", "message", "details"}
    assert body["errorCode"] == error_code
    assert isinstance(body["message"], str)
    assert body["message"]


class RecordingGateway:
    def __init__(self) -> None:
        self.objectives: tuple[ObjectiveInfo, ...] = ()
        self.pages: dict[tuple[str, int, int], LeaderboardPage] = {}
        self.definitions: tuple[AdvancementDefinition, ...] = ()
        self.player_advancements: dict[str, Mapping[str, bool]] = {}
        self.list_objectives_calls = 0
        self.page_calls: list[tuple[str, int, int]] = []
        self.definition_calls = 0
        self.player_advancement_calls: list[str] = []
        self.list_objectives_error: Exception | None = None
        self.page_error: Exception | None = None
        self.definition_error: Exception | None = None
        self.player_error: Exception | None = None

    async def list_objectives(self) -> tuple[ObjectiveInfo, ...]:
        self.list_objectives_calls += 1
        if self.list_objectives_error is not None:
            raise self.list_objectives_error
        return self.objectives

    async def get_leaderboard_page(
        self,
        objective: str,
        page: int,
        limit: int,
    ) -> LeaderboardPage:
        self.page_calls.append((objective, page, limit))
        if self.page_error is not None:
            raise self.page_error
        try:
            return self.pages[(objective, page, limit)]
        except KeyError:
            raise not_found(
                f"Objective '{objective}' not found.",
                {"objective": objective},
            ) from None

    async def get_advancement_definitions(
        self,
    ) -> tuple[AdvancementDefinition, ...]:
        self.definition_calls += 1
        if self.definition_error is not None:
            raise self.definition_error
        return self.definitions

    async def get_player_advancements(self, player: str) -> Mapping[str, bool]:
        self.player_advancement_calls.append(player)
        if self.player_error is not None:
            raise self.player_error
        try:
            return self.player_advancements[player]
        except KeyError:
            raise player_not_found(
                f"Player '{player}' not found.",
                {"player": player},
            ) from None
