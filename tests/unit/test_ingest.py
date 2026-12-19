from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from app.core.config import Settings
from app.domain.advancements import AdvancementDefinition
from app.domain.models import (
    LeaderboardPage,
    LeaderboardScore,
    ObjectiveInfo,
)
from app.jobs import ingest
from app.jobs.ingest import run_ingest
from app.snapshot.store import FileSnapshotStore

REPO_ROOT = Path(__file__).resolve().parents[2]


class _StubGateway:
    def __init__(
        self,
        objectives: tuple[ObjectiveInfo, ...],
        pages: dict[tuple[str, int, int], LeaderboardPage],
    ) -> None:
        self._objectives = objectives
        self._pages = pages

    async def list_objectives(self) -> tuple[ObjectiveInfo, ...]:
        return self._objectives

    async def get_leaderboard_page(
        self, objective: str, page: int, limit: int
    ) -> LeaderboardPage:
        return self._pages[(objective, page, limit)]

    async def get_advancement_definitions(
        self,
    ) -> tuple[AdvancementDefinition, ...]:
        return ()

    async def get_player_advancements(self, player: str) -> Mapping[str, bool]:
        return {}


def _settings(snapshot_dir: Path, *, keep: int = 3) -> Settings:
    return Settings(
        leaderboard_config_path=str(REPO_ROOT / "config" / "leaderboards.json"),
        snapshot_dir=str(snapshot_dir),
        snapshot_keep=keep,
    )


def _gateway() -> _StubGateway:
    objectives = (ObjectiveInfo("Zenith", "Zenith", "Combat"),)
    pages = {
        ("Zenith", 1, 100): LeaderboardPage(
            objective="Zenith",
            display_name="Zenith",
            category="Combat",
            page=1,
            limit=100,
            total=1,
            scores=(LeaderboardScore("Alice", 500, 1),),
        )
    }
    return _StubGateway(objectives, pages)


async def test_run_ingest_writes_snapshot_and_pointer(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = FileSnapshotStore(tmp_path)

    snapshot = await run_ingest(settings, gateway=_gateway(), store=store)

    assert snapshot.objectives[0].weighted is True
    assert snapshot.weight_leaderboard[0].player == "Alice"
    assert snapshot.weight_leaderboard[0].weight == pytest.approx(
        1291.9988081494862, rel=1e-9
    )
    assert snapshot.generated_at.endswith("+00:00")

    pointer = tmp_path / "latest"
    assert pointer.exists()
    filename = pointer.read_text(encoding="utf-8").strip()
    assert (tmp_path / filename).exists()
    assert await FileSnapshotStore(tmp_path).load() == snapshot


async def test_run_ingest_uses_settings_snapshot_dir_when_store_omitted(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "snapshots"
    settings = _settings(directory, keep=2)

    snapshot = await run_ingest(settings, gateway=_gateway())

    assert (directory / "latest").exists()
    assert await FileSnapshotStore(directory, keep=2).load() == snapshot


async def test_main_runs_ingest_with_settings(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    called: list[Settings | None] = []

    async def fake_run_ingest(settings: Settings | None = None) -> None:
        called.append(settings)

    monkeypatch.setattr(ingest, "get_settings", lambda: settings)
    monkeypatch.setattr(ingest, "run_ingest", fake_run_ingest)

    await ingest.main()

    assert called == [settings]


async def test_main_reraises_ingest_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)

    async def failing_run_ingest(settings: Settings | None = None) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(ingest, "get_settings", lambda: settings)
    monkeypatch.setattr(ingest, "run_ingest", failing_run_ingest)

    with pytest.raises(RuntimeError, match="boom"):
        await ingest.main()
