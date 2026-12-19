from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from app.core.cache import AsyncTTLCache
from app.core.config import PLAYER_HEAD_TTL_SECONDS
from app.core.errors import rate_limited, upstream_unavailable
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


class _FakeHeadProvider:
    def __init__(self, image: bytes = b"\x89PNG\r\n\x1a\nhead") -> None:
        self.image = image
        self.calls: list[str] = []
        self.error: Exception | None = None

    async def get_head(self, player: str) -> bytes:
        self.calls.append(player)
        if self.error is not None:
            raise self.error
        return self.image


async def test_player_head_returns_png_and_is_cached(tmp_path: Path) -> None:
    await _write_snapshot(tmp_path)
    provider = _FakeHeadProvider()
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
        head_provider=provider,
    )

    async with client_for(app) as client:
        first = await client.get("/api/v1/players/Alice/head")
        second = await client.get("/api/v1/players/alice/head")

    assert first.status_code == 200
    assert first.headers["content-type"] == "image/png"
    assert first.headers["cache-control"].startswith("public, max-age=")
    assert first.headers["x-content-type-options"] == "nosniff"
    assert first.content == provider.image
    assert second.status_code == 200
    assert second.content == provider.image
    assert provider.calls == ["Alice"]


async def test_player_head_unknown_player_returns_404(tmp_path: Path) -> None:
    await _write_snapshot(tmp_path)
    provider = _FakeHeadProvider()
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
        head_provider=provider,
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/players/NoSuchPlayer/head")

    assert response.status_code == 404
    assert_error_envelope(response.json(), "ERR_PLAYER_NOT_FOUND")
    assert provider.calls == []


async def test_player_head_provider_error_returns_502(tmp_path: Path) -> None:
    await _write_snapshot(tmp_path)
    provider = _FakeHeadProvider()
    provider.error = upstream_unavailable("head provider down")
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
        head_provider=provider,
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/players/Alice/head")

    assert response.status_code == 502
    assert_error_envelope(response.json(), "ERR_UPSTREAM_UNAVAILABLE")


async def test_player_head_rate_limited_returns_429_with_retry_after(
    tmp_path: Path,
) -> None:
    await _write_snapshot(tmp_path)
    provider = _FakeHeadProvider()
    provider.error = rate_limited(
        "head provider rate limited",
        retry_after_seconds=12.0,
    )
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
        head_provider=provider,
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/players/Alice/head")

    assert response.status_code == 429
    assert_error_envelope(response.json(), "ERR_RATE_LIMITED")
    assert response.headers["retry-after"] == "12"


async def test_player_head_without_snapshot_returns_503(tmp_path: Path) -> None:
    provider = _FakeHeadProvider()
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
        head_provider=provider,
    )

    async with client_for(app) as client:
        response = await client.get("/api/v1/players/Alice/head")

    assert response.status_code == 503
    assert_error_envelope(response.json(), "ERR_SNAPSHOT_UNAVAILABLE")
    assert provider.calls == []


async def test_player_head_is_served_from_disk_cache_after_restart(
    tmp_path: Path,
) -> None:
    await _write_snapshot(tmp_path)
    first_provider = _FakeHeadProvider(image=b"first-image")
    first_app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
        head_provider=first_provider,
    )

    async with client_for(first_app) as client:
        first = await client.get("/api/v1/players/Alice/head")
    assert first.status_code == 200
    assert first_provider.calls == ["Alice"]

    second_provider = _FakeHeadProvider(image=b"second-image")
    second_app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
        head_provider=second_provider,
    )

    async with client_for(second_app) as client:
        second = await client.get("/api/v1/players/Alice/head")

    assert second.status_code == 200
    assert second.content == b"first-image"
    assert second_provider.calls == []


async def test_player_head_serves_stale_disk_entry_when_provider_fails(
    tmp_path: Path,
) -> None:
    await _write_snapshot(tmp_path)
    provider = _FakeHeadProvider(image=b"cached-image")
    app = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
        head_provider=provider,
    )

    async with client_for(app) as client:
        first = await client.get("/api/v1/players/Alice/head")
    assert first.status_code == 200

    old = time.time() - PLAYER_HEAD_TTL_SECONDS * 2
    head_files = list((tmp_path / "heads").glob("*.png"))
    assert head_files
    for path in head_files:
        os.utime(path, (old, old))

    failing = _FakeHeadProvider()
    failing.error = upstream_unavailable(
        "rate limited",
        {"status": 429},
    )
    restarted = create_app(
        make_settings(tmp_path),
        gateway=RecordingGateway(),
        cache=AsyncTTLCache(),
        snapshot_store=FileSnapshotStore(tmp_path),
        head_provider=failing,
    )

    async with client_for(restarted) as client:
        response = await client.get("/api/v1/players/Alice/head")
        again = await client.get("/api/v1/players/Alice/head")

    assert response.status_code == 200
    assert response.content == b"cached-image"
    assert again.status_code == 200
    assert again.content == b"cached-image"
    # The stale fallback is not cached as fresh, so the provider is retried.
    assert failing.calls == ["Alice", "Alice"]
