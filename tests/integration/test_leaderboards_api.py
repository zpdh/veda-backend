from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx

from app.core.cache import AsyncTTLCache
from app.core.errors import upstream_unavailable
from app.domain.models import (
    LeaderboardPage,
    LeaderboardScore,
    ObjectiveInfo,
    Snapshot,
    SnapshotObjective,
    WeightEntry,
)
from app.integrations.monumenta.client import MonumentaClient
from app.main import create_app
from app.snapshot.store import FileSnapshotStore
from tests.integration.helpers import (
    RecordingGateway,
    assert_error_envelope,
    client_for,
    make_settings,
    no_sleep,
)

API_BASE = "https://api.test"


def _zenith_page(page: int = 2, limit: int = 50) -> LeaderboardPage:
    return LeaderboardPage(
        objective="Zenith",
        display_name="Zenith",
        category="Combat",
        page=page,
        limit=limit,
        total=120,
        scores=(
            LeaderboardScore(name="Alice", score=100, rank=51),
            LeaderboardScore(name="Bob", score=90, rank=52),
        ),
    )


async def test_list_objectives_live_is_cached_and_marks_weighted(
    tmp_path: Path,
) -> None:
    gateway = RecordingGateway()
    gateway.objectives = (
        ObjectiveInfo(objective="Zenith", display_name="Zenith", category="Combat"),
        ObjectiveInfo(
            objective="DoesNotExist",
            display_name="Does Not Exist",
            category="Misc",
        ),
    )
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        first = await client.get("/api/v1/leaderboards")
        second = await client.get("/api/v1/leaderboards")

    assert first.status_code == 200
    assert second.status_code == 200
    assert gateway.list_objectives_calls == 1
    body = first.json()
    assert body == {
        "objectives": [
            {
                "objective": "Zenith",
                "displayName": "Zenith",
                "category": "Combat",
                "weighted": True,
            },
            {
                "objective": "DoesNotExist",
                "displayName": "Does Not Exist",
                "category": "Misc",
                "weighted": False,
            },
        ]
    }
    assert set(body.keys()) == {"objectives"}
    assert set(body["objectives"][0].keys()) == {
        "objective",
        "displayName",
        "category",
        "weighted",
    }


async def test_list_objectives_uses_snapshot_when_loaded(tmp_path: Path) -> None:
    snapshot = Snapshot(
        generated_at="2026-12-18T12:00:00+00:00",
        objectives=(
            SnapshotObjective(
                objective="Zenith",
                display_name="Zenith",
                category="Combat",
                weighted=True,
                total=1,
                entries=(),
            ),
            SnapshotObjective(
                objective="Other",
                display_name="Other Board",
                category="Misc",
                weighted=False,
                total=0,
                entries=(),
            ),
        ),
        weight_leaderboard=(),
        players={},
    )
    await FileSnapshotStore(tmp_path).write(snapshot)
    gateway = RecordingGateway()
    gateway.list_objectives_error = AssertionError("gateway should not be used")
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/leaderboards")

    assert response.status_code == 200
    assert gateway.list_objectives_calls == 0
    assert response.json() == {
        "objectives": [
            {
                "objective": "Zenith",
                "displayName": "Zenith",
                "category": "Combat",
                "weighted": True,
            },
            {
                "objective": "Other",
                "displayName": "Other Board",
                "category": "Misc",
                "weighted": False,
            },
        ]
    }


async def test_leaderboard_page_mirrors_upstream_and_is_cached(
    tmp_path: Path,
) -> None:
    gateway = RecordingGateway()
    gateway.pages[("Zenith", 2, 50)] = _zenith_page()
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        first = await client.get("/api/v1/leaderboards/Zenith?page=2&limit=50")
        second = await client.get("/api/v1/leaderboards/Zenith?page=2&limit=50")

    assert first.status_code == 200
    assert second.status_code == 200
    assert gateway.page_calls == [("Zenith", 2, 50)]
    assert first.json() == {
        "objective": "Zenith",
        "displayName": "Zenith",
        "category": "Combat",
        "page": 2,
        "limit": 50,
        "total": 120,
        "scores": [
            {"name": "Alice", "score": 100, "rank": 51},
            {"name": "Bob", "score": 90, "rank": 52},
        ],
    }


async def test_leaderboard_page_forwards_default_pagination(
    tmp_path: Path,
) -> None:
    gateway = RecordingGateway()
    gateway.pages[("Zenith", 1, 100)] = _zenith_page(page=1, limit=100)
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/leaderboards/Zenith")

    assert response.status_code == 200
    assert gateway.page_calls == [("Zenith", 1, 100)]
    assert response.json()["page"] == 1
    assert response.json()["limit"] == 100


async def test_unknown_objective_returns_not_found_envelope(
    tmp_path: Path,
) -> None:
    gateway = RecordingGateway()
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/leaderboards/DoesNotExist")

    assert response.status_code == 404
    assert_error_envelope(response.json(), "ERR_NOT_FOUND")


@pytest.mark.parametrize(
    "query",
    ["page=0", "limit=0", "limit=101"],
)
async def test_invalid_pagination_returns_validation_envelope(
    tmp_path: Path,
    query: str,
) -> None:
    gateway = RecordingGateway()
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get(f"/api/v1/leaderboards/Zenith?{query}")

    assert response.status_code == 422
    assert_error_envelope(response.json(), "ERR_INVALID_REQUEST")
    assert gateway.page_calls == []


async def test_upstream_5xx_maps_to_502_without_stale_cache(
    tmp_path: Path,
) -> None:
    async with httpx.AsyncClient(base_url=API_BASE) as http_client:
        with respx.mock(assert_all_called=False) as mock:
            route = mock.get(
                f"{API_BASE}/leaderboards/Zenith",
                params={"page": 2, "limit": 50},
            ).mock(
                side_effect=[
                    httpx.Response(503),
                    httpx.Response(503),
                    httpx.Response(503),
                ]
            )
            app = create_app(
                make_settings(tmp_path),
                gateway=MonumentaClient(http_client, sleep=no_sleep),
                cache=AsyncTTLCache(),
                snapshot_store=FileSnapshotStore(tmp_path),
            )
            async with client_for(app) as client:
                response = await client.get(
                    "/api/v1/leaderboards/Zenith?page=2&limit=50"
                )

    assert response.status_code == 502
    assert_error_envelope(response.json(), "ERR_UPSTREAM_UNAVAILABLE")
    assert route.call_count == 3


async def test_upstream_timeout_maps_to_504_without_stale_cache(
    tmp_path: Path,
) -> None:
    async with httpx.AsyncClient(base_url=API_BASE) as http_client:
        with respx.mock(assert_all_called=False) as mock:
            route = mock.get(
                f"{API_BASE}/leaderboards/Zenith",
                params={"page": 2, "limit": 50},
            ).mock(side_effect=httpx.ReadTimeout("timed out"))
            app = create_app(
                make_settings(tmp_path),
                gateway=MonumentaClient(http_client, sleep=no_sleep),
                cache=AsyncTTLCache(),
                snapshot_store=FileSnapshotStore(tmp_path),
            )
            async with client_for(app) as client:
                response = await client.get(
                    "/api/v1/leaderboards/Zenith?page=2&limit=50"
                )

    assert response.status_code == 504
    assert_error_envelope(response.json(), "ERR_UPSTREAM_TIMEOUT")
    assert route.call_count == 3


async def test_leaderboard_page_serves_stale_cache_on_refresh_error(
    tmp_path: Path,
) -> None:
    now = [0.0]
    cache = AsyncTTLCache(clock=lambda: now[0])
    gateway = RecordingGateway()
    gateway.pages[("Zenith", 1, 100)] = _zenith_page(page=1, limit=100)
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=cache,
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        first = await client.get("/api/v1/leaderboards/Zenith")
        now[0] = 301.0
        gateway.page_error = upstream_unavailable()
        second = await client.get("/api/v1/leaderboards/Zenith")

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json() == first.json()
    assert gateway.page_calls == [("Zenith", 1, 100), ("Zenith", 1, 100)]


async def test_weight_leaderboard_is_served_from_snapshot(
    tmp_path: Path,
) -> None:
    snapshot = Snapshot(
        generated_at="2026-12-18T12:00:00+00:00",
        objectives=(),
        weight_leaderboard=(
            WeightEntry(rank=1, player="Alice", weight=1291.9988081494862),
            WeightEntry(rank=2, player="Bob", weight=10.5),
            WeightEntry(rank=3, player="Charlie", weight=3.333),
        ),
        players={},
    )
    await FileSnapshotStore(tmp_path).write(snapshot)
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/leaderboards/weight?page=1&limit=2")

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "generatedAt": "2026-12-18T12:00:00+00:00",
        "page": 1,
        "limit": 2,
        "total": 3,
        "entries": [
            {"rank": 1, "player": "Alice", "weight": 1292.0},
            {"rank": 2, "player": "Bob", "weight": 10.5},
        ],
    }
    assert set(body.keys()) == {
        "generatedAt",
        "page",
        "limit",
        "total",
        "entries",
    }


async def test_weight_leaderboard_paginates_remaining_entries(
    tmp_path: Path,
) -> None:
    snapshot = Snapshot(
        generated_at="2026-12-18T12:00:00+00:00",
        objectives=(),
        weight_leaderboard=(
            WeightEntry(rank=1, player="Alice", weight=100.0),
            WeightEntry(rank=2, player="Bob", weight=50.0),
            WeightEntry(rank=3, player="Charlie", weight=10.0),
        ),
        players={},
    )
    await FileSnapshotStore(tmp_path).write(snapshot)
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/leaderboards/weight?page=2&limit=2")

    assert response.status_code == 200
    body = response.json()
    assert body["page"] == 2
    assert body["total"] == 3
    assert body["entries"] == [{"rank": 3, "player": "Charlie", "weight": 10.0}]


async def test_leaderboard_page_is_served_from_snapshot_without_gateway(
    tmp_path: Path,
) -> None:
    snapshot = Snapshot(
        generated_at="2026-12-18T12:00:00+00:00",
        objectives=(
            SnapshotObjective(
                objective="Zenith",
                display_name="Zenith",
                category="Combat",
                weighted=True,
                total=3,
                entries=(
                    LeaderboardScore(name="Alice", score=300, rank=1),
                    LeaderboardScore(name="Bob", score=200, rank=2),
                    LeaderboardScore(name="Charlie", score=100, rank=3),
                ),
            ),
        ),
        weight_leaderboard=(),
        players={},
    )
    await FileSnapshotStore(tmp_path).write(snapshot)
    gateway = RecordingGateway()
    gateway.page_error = AssertionError("gateway should not be used")
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        first = await client.get("/api/v1/leaderboards/Zenith?page=1&limit=2")
        second = await client.get("/api/v1/leaderboards/Zenith?page=2&limit=2")

    assert first.status_code == 200
    assert first.json() == {
        "objective": "Zenith",
        "displayName": "Zenith",
        "category": "Combat",
        "page": 1,
        "limit": 2,
        "total": 3,
        "scores": [
            {"name": "Alice", "score": 300, "rank": 1},
            {"name": "Bob", "score": 200, "rank": 2},
        ],
    }
    assert second.status_code == 200
    assert second.json()["scores"] == [
        {"name": "Charlie", "score": 100, "rank": 3},
    ]
    assert gateway.page_calls == []


async def test_weight_leaderboard_without_snapshot_returns_503(
    tmp_path: Path,
) -> None:
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/leaderboards/weight")

    assert response.status_code == 503
    assert_error_envelope(response.json(), "ERR_SNAPSHOT_UNAVAILABLE")


async def test_unhandled_error_returns_internal_envelope(tmp_path: Path) -> None:
    gateway = RecordingGateway()
    gateway.list_objectives_error = RuntimeError("boom")
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app, raise_app_exceptions=False) as client:
        response = await client.get("/api/v1/leaderboards")

    assert response.status_code == 500
    assert_error_envelope(response.json(), "ERR_INTERNAL")
