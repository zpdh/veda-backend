from __future__ import annotations

from pathlib import Path

import pytest

from app.core.cache import AsyncTTLCache
from app.domain.models import (
    PlayerEntry,
    PlayerProfile,
    Snapshot,
    SnapshotObjective,
)
from app.main import create_app
from app.snapshot.store import FileSnapshotStore
from tests.integration.helpers import (
    RecordingGateway,
    assert_error_envelope,
    client_for,
    make_settings,
)


def _snapshot() -> Snapshot:
    return Snapshot(
        generated_at="2026-12-18T12:00:00+00:00",
        objectives=(
            SnapshotObjective(
                objective="Zenith",
                display_name="Zenith",
                category="Combat",
                weighted=True,
                total=2,
                entries=(),
            ),
            SnapshotObjective(
                objective="DoesNotExist",
                display_name="Does Not Exist",
                category="Misc",
                weighted=False,
                total=2,
                entries=(),
            ),
        ),
        weight_leaderboard=(),
        players={
            "alice": PlayerProfile(
                player="Alice",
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
            "wucat": PlayerProfile(
                player="wucat",
                weight=3.0,
                weight_rank=4,
                total_entries=1,
                entries=(
                    PlayerEntry(
                        objective="Zenith",
                        display_name="Zenith",
                        category="Combat",
                        score=10,
                        rank=3,
                        total=2,
                        weighted=True,
                    ),
                ),
            ),
            "wucatgoty": PlayerProfile(
                player="Wucatgoty",
                weight=1291.9988081494862,
                weight_rank=1,
                total_entries=2,
                entries=(
                    PlayerEntry(
                        objective="DoesNotExist",
                        display_name="Does Not Exist",
                        category="Misc",
                        score=5,
                        rank=2,
                        total=2,
                        weighted=False,
                    ),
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
            "wuclone": PlayerProfile(
                player="WuClone",
                weight=7.5,
                weight_rank=3,
                total_entries=1,
                entries=(
                    PlayerEntry(
                        objective="Zenith",
                        display_name="Zenith",
                        category="Combat",
                        score=50,
                        rank=1,
                        total=2,
                        weighted=True,
                    ),
                ),
            ),
        },
    )


async def _write_snapshot(tmp_path: Path) -> None:
    await FileSnapshotStore(tmp_path).write(_snapshot())


async def test_prefix_search_is_case_insensitive_and_sorted(
    tmp_path: Path,
) -> None:
    await _write_snapshot(tmp_path)
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        lower = await client.get("/api/v1/players?q=wuc&limit=10")
        upper = await client.get("/api/v1/players?q=WUC&limit=10")

    assert lower.status_code == 200
    assert upper.status_code == 200
    expected = {"players": ["wucat", "Wucatgoty", "WuClone"]}
    assert lower.json() == expected
    assert upper.json() == expected
    assert set(lower.json().keys()) == {"players"}


async def test_prefix_search_respects_limit_and_empty_query(
    tmp_path: Path,
) -> None:
    await _write_snapshot(tmp_path)
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        limited = await client.get("/api/v1/players?q=wuc&limit=2")
        all_players = await client.get("/api/v1/players")

    assert limited.status_code == 200
    assert limited.json() == {"players": ["wucat", "Wucatgoty"]}
    assert all_players.status_code == 200
    assert all_players.json() == {
        "players": ["Alice", "wucat", "Wucatgoty", "WuClone"]
    }


@pytest.mark.parametrize("query", ["limit=0", "limit=101"])
async def test_prefix_search_rejects_invalid_limit(
    tmp_path: Path,
    query: str,
) -> None:
    await _write_snapshot(tmp_path)
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get(f"/api/v1/players?{query}")

    assert response.status_code == 422
    assert_error_envelope(response.json(), "ERR_INVALID_REQUEST")


async def test_player_search_without_snapshot_returns_503(
    tmp_path: Path,
) -> None:
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/players?q=wuc")

    assert response.status_code == 503
    assert_error_envelope(response.json(), "ERR_SNAPSHOT_UNAVAILABLE")


async def test_player_profile_is_sorted_and_case_insensitive(
    tmp_path: Path,
) -> None:
    await _write_snapshot(tmp_path)
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        lower = await client.get("/api/v1/players/wucatgoty")
        mixed = await client.get("/api/v1/players/WUCATgoty")

    assert lower.status_code == 200
    assert mixed.status_code == 200
    assert mixed.json() == lower.json()
    body = lower.json()
    assert body == {
        "player": "Wucatgoty",
        "weight": 1291.9988081494862,
        "weightRank": 1,
        "totalEntries": 2,
        "entries": [
            {
                "objective": "Zenith",
                "displayName": "Zenith",
                "category": "Combat",
                "score": 500,
                "rank": 1,
                "total": 2,
                "weighted": True,
            },
            {
                "objective": "DoesNotExist",
                "displayName": "Does Not Exist",
                "category": "Misc",
                "score": 5,
                "rank": 2,
                "total": 2,
                "weighted": False,
            },
        ],
    }
    assert set(body.keys()) == {
        "player",
        "weight",
        "weightRank",
        "totalEntries",
        "entries",
    }


async def test_unknown_player_returns_not_found_envelope(
    tmp_path: Path,
) -> None:
    await _write_snapshot(tmp_path)
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/players/NoSuchPlayer")

    assert response.status_code == 404
    body = response.json()
    assert_error_envelope(body, "ERR_PLAYER_NOT_FOUND")
    assert body["details"] == {"player": "NoSuchPlayer"}


async def test_player_profile_without_snapshot_returns_503(
    tmp_path: Path,
) -> None:
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/players/wucatgoty")

    assert response.status_code == 503
    assert_error_envelope(response.json(), "ERR_SNAPSHOT_UNAVAILABLE")
