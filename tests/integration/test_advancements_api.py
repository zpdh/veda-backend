from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx

from app.core.cache import AsyncTTLCache
from app.core.errors import upstream_timeout, upstream_unavailable
from app.domain.advancements import AdvancementDefinition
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


async def test_achievement_progress_excludes_limited_and_unknown(
    tmp_path: Path,
) -> None:
    gateway = RecordingGateway()
    gateway.definitions = (
        AdvancementDefinition("DataVersion"),
        AdvancementDefinition("AdvA"),
        AdvancementDefinition("AdvB"),
        AdvancementDefinition("AdvLimited", limited_edition=True),
    )
    gateway.player_advancements["wucatgoty"] = {
        "DataVersion": True,
        "AdvA": True,
        "AdvB": False,
        "AdvLimited": True,
        "AdvUnknown": True,
    }
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/players/wucatgoty/achievements")

    assert response.status_code == 200
    body = response.json()
    assert body == {"player": "wucatgoty", "completed": 1, "total": 2}
    assert set(body.keys()) == {"player", "completed", "total"}


async def test_achievement_caches_definitions_and_player_data(
    tmp_path: Path,
) -> None:
    gateway = RecordingGateway()
    gateway.definitions = (
        AdvancementDefinition("AdvA"),
        AdvancementDefinition("AdvB"),
        AdvancementDefinition("AdvC"),
    )
    gateway.player_advancements["wucatgoty"] = {"AdvA": True, "AdvC": True}
    gateway.player_advancements["second"] = {"AdvB": True}
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        first = await client.get("/api/v1/players/wucatgoty/achievements")
        repeated = await client.get("/api/v1/players/wucatgoty/achievements")
        upper = await client.get("/api/v1/players/WUCATgoty/achievements")
        other = await client.get("/api/v1/players/second/achievements")

    assert first.status_code == 200
    assert repeated.json() == first.json()
    assert upper.json() == {
        "player": "WUCATgoty",
        "completed": 2,
        "total": 3,
    }
    assert other.json() == {"player": "second", "completed": 1, "total": 3}
    assert gateway.definition_calls == 1
    assert gateway.player_advancement_calls == ["wucatgoty", "second"]


async def test_achievement_missing_player_returns_404_envelope(
    tmp_path: Path,
) -> None:
    gateway = RecordingGateway()
    gateway.definitions = (AdvancementDefinition("AdvA"),)
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/players/Ghost/achievements")

    assert response.status_code == 404
    body = response.json()
    assert_error_envelope(body, "ERR_PLAYER_NOT_FOUND")
    assert body["details"] == {"player": "Ghost"}


@pytest.mark.parametrize(
    ("error", "status_code", "error_code"),
    [
        (upstream_unavailable(), 502, "ERR_UPSTREAM_UNAVAILABLE"),
        (upstream_timeout(), 504, "ERR_UPSTREAM_TIMEOUT"),
    ],
)
async def test_achievement_upstream_failure_maps_to_error_envelope(
    tmp_path: Path,
    error: Exception,
    status_code: int,
    error_code: str,
) -> None:
    gateway = RecordingGateway()
    gateway.definition_error = error
    app = create_app(
        make_settings(tmp_path),
        gateway=gateway,
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/players/wucatgoty/achievements")

    assert response.status_code == status_code
    assert_error_envelope(response.json(), error_code)


async def test_achievement_upstream_404_maps_through_real_client(
    tmp_path: Path,
) -> None:
    async with httpx.AsyncClient(base_url=API_BASE) as http_client:
        with respx.mock(assert_all_called=False) as mock:
            definitions_route = mock.get(f"{API_BASE}/advancements").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "DataVersion": 4,
                        "AdvA": {
                            "id": "AdvA",
                            "limited_edition": False,
                            "displayName": "Adv A",
                        },
                        "AdvLimited": {
                            "id": "AdvLimited",
                            "limited_edition": True,
                            "displayName": "Adv Limited",
                        },
                    },
                )
            )
            player_route = mock.get(f"{API_BASE}/advancement/Ghost").mock(
                return_value=httpx.Response(404, json={"error": "not found"})
            )
            app = create_app(
                make_settings(tmp_path),
                gateway=MonumentaClient(http_client, sleep=no_sleep),
                cache=AsyncTTLCache(),
                snapshot_store=FileSnapshotStore(tmp_path),
            )
            async with client_for(app) as client:
                response = await client.get(
                    "/api/v1/players/Ghost/achievements"
                )

    assert response.status_code == 404
    body = response.json()
    assert_error_envelope(body, "ERR_PLAYER_NOT_FOUND")
    assert body["details"] == {"player": "Ghost"}
    assert definitions_route.call_count == 1
    assert player_route.call_count == 1


async def test_achievement_upstream_5xx_maps_to_502_through_real_client(
    tmp_path: Path,
) -> None:
    async with httpx.AsyncClient(base_url=API_BASE) as http_client:
        with respx.mock(assert_all_called=False) as mock:
            route = mock.get(f"{API_BASE}/advancements").mock(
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
                    "/api/v1/players/wucatgoty/achievements"
                )

    assert response.status_code == 502
    assert_error_envelope(response.json(), "ERR_UPSTREAM_UNAVAILABLE")
    assert route.call_count == 3
