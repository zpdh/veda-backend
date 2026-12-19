from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI

from app.core.cache import AsyncTTLCache
from app.core.config import Settings
from app.domain.advancements import AdvancementDefinition
from app.domain.models import (
    LeaderboardPage,
    LeaderboardScore,
    ObjectiveInfo,
    PlayerEntry,
    PlayerProfile,
    Snapshot,
    SnapshotObjective,
    WeightEntry,
)
from app.main import create_app
from app.snapshot.store import FileSnapshotStore

REPO_ROOT = Path(__file__).resolve().parents[2]


class _StubGateway:
    async def list_objectives(self) -> tuple[ObjectiveInfo, ...]:
        return ()

    async def get_leaderboard_page(
        self, objective: str, page: int, limit: int
    ) -> LeaderboardPage:
        raise AssertionError("gateway is not used by meta tests")

    async def get_advancement_definitions(
        self,
    ) -> tuple[AdvancementDefinition, ...]:
        return ()

    async def get_player_advancements(self, player: str) -> Mapping[str, bool]:
        return {}


class _FakeSnapshotStore:
    def __init__(self, snapshot: Snapshot | None) -> None:
        self._snapshot = snapshot
        self.load_calls = 0

    async def get_current(self) -> Snapshot | None:
        return self._snapshot

    async def load(self) -> Snapshot | None:
        self.load_calls += 1
        return self._snapshot

    async def write(self, snapshot: Snapshot) -> str:
        self._snapshot = snapshot
        return "fake"


def _settings(snapshot_dir: Path) -> Settings:
    return Settings(
        leaderboard_config_path=str(REPO_ROOT / "config" / "leaderboards.json"),
        snapshot_dir=str(snapshot_dir),
    )


def _sample_snapshot(generated_at: str) -> Snapshot:
    return Snapshot(
        generated_at=generated_at,
        objectives=(
            SnapshotObjective(
                objective="Zenith",
                display_name="Zenith",
                category="Combat",
                weighted=True,
                total=2,
                entries=(
                    LeaderboardScore("Alice", 500, 1),
                    LeaderboardScore("Bob", 100, 2),
                ),
            ),
        ),
        weight_leaderboard=(
            WeightEntry(rank=1, player="Alice", weight=1291.9988081494862),
            WeightEntry(rank=2, player="Bob", weight=10.5),
        ),
        players={
            "alice": PlayerProfile(
                player="Alice",
                weight=1291.9988081494862,
                weight_rank=1,
                total_entries=1,
                entries=(
                    PlayerEntry(
                        objective="Zenith",
                        display_name="Zenith",
                        category="Combat",
                        score=500,
                        rank=1,
                        total=2,
                        weighted=True,
                    ),
                ),
            ),
            "bob": PlayerProfile(
                player="Bob",
                weight=10.5,
                weight_rank=2,
                total_entries=1,
                entries=(
                    PlayerEntry(
                        objective="Zenith",
                        display_name="Zenith",
                        category="Combat",
                        score=100,
                        rank=2,
                        total=2,
                        weighted=True,
                    ),
                ),
            ),
        },
    )


@asynccontextmanager
async def _client_for(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        yield client


async def test_meta_returns_null_without_snapshot(tmp_path: Path) -> None:
    app = create_app(
        _settings(tmp_path),
        gateway=_StubGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with _client_for(app) as client:
        meta_response = await client.get("/api/v1/meta")
        health_response = await client.get("/api/v1/healthz")

    assert meta_response.status_code == 200
    assert meta_response.json() == {"snapshot": None}
    assert health_response.status_code == 200
    assert health_response.json() == {"status": "ok"}


async def test_meta_reports_snapshot_summary_with_camel_case_keys(
    tmp_path: Path,
) -> None:
    snapshot = _sample_snapshot("2026-12-18T12:00:00+00:00")
    await FileSnapshotStore(tmp_path).write(snapshot)
    app = create_app(
        _settings(tmp_path),
        gateway=_StubGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with _client_for(app) as client:
        response = await client.get("/api/v1/meta")

    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"snapshot"}
    assert body["snapshot"] == {
        "generatedAt": "2026-12-18T12:00:00+00:00",
        "objectives": 1,
        "players": 2,
    }
    assert set(body["snapshot"].keys()) == {
        "generatedAt",
        "objectives",
        "players",
    }


async def test_meta_hot_reloads_snapshot_without_restart(tmp_path: Path) -> None:
    snapshot_a = _sample_snapshot("2026-12-18T12:00:00+00:00")
    snapshot_b = _sample_snapshot("2026-12-18T12:10:00+00:00")
    await FileSnapshotStore(tmp_path).write(snapshot_a)
    app = create_app(
        _settings(tmp_path),
        gateway=_StubGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with _client_for(app) as client:
        first = await client.get("/api/v1/meta")
        assert first.json()["snapshot"]["generatedAt"] == (
            "2026-12-18T12:00:00+00:00"
        )

        await FileSnapshotStore(tmp_path).write(snapshot_b)
        second = await client.get("/api/v1/meta")
        assert second.json()["snapshot"]["generatedAt"] == (
            "2026-12-18T12:10:00+00:00"
        )


async def test_corrupt_snapshot_at_startup_reports_null_and_health_works(
    tmp_path: Path,
) -> None:
    (tmp_path / "snapshot-corrupt.json.gz").write_bytes(b"not a gzip")
    (tmp_path / "latest").write_text(
        "snapshot-corrupt.json.gz\n",
        encoding="utf-8",
    )
    app = create_app(
        _settings(tmp_path),
        gateway=_StubGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with _client_for(app) as client:
        meta_response = await client.get("/api/v1/meta")
        health_response = await client.get("/api/v1/healthz")

    assert meta_response.status_code == 200
    assert meta_response.json() == {"snapshot": None}
    assert health_response.status_code == 200


async def test_meta_works_with_injected_fake_store(tmp_path: Path) -> None:
    snapshot = _sample_snapshot("2026-12-18T12:00:00+00:00")
    store = _FakeSnapshotStore(snapshot)
    app = create_app(
        _settings(tmp_path),
        gateway=_StubGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=store,
    )

    async with _client_for(app) as client:
        response = await client.get("/api/v1/meta")

    assert response.status_code == 200
    assert response.json()["snapshot"] == {
        "generatedAt": "2026-12-18T12:00:00+00:00",
        "objectives": 1,
        "players": 2,
    }


async def test_lifespan_loads_snapshot_and_stops_background_tasks(
    tmp_path: Path,
) -> None:
    snapshot = _sample_snapshot("2026-12-18T12:00:00+00:00")
    await FileSnapshotStore(tmp_path).write(snapshot)
    app = create_app(
        _settings(tmp_path),
        gateway=_StubGateway(),
        cache=AsyncTTLCache(),
    )

    async with app.router.lifespan_context(app), _client_for(app) as client:
        response = await client.get("/api/v1/meta")

    assert response.status_code == 200
    assert response.json()["snapshot"]["generatedAt"] == (
        "2026-12-18T12:00:00+00:00"
    )
