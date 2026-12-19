from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable

import httpx
import pytest
import respx

from app.core.errors import AppError
from app.domain.advancements import AdvancementDefinition
from app.domain.models import (
    LeaderboardPage,
    LeaderboardScore,
    ObjectiveInfo,
)
from app.integrations.monumenta.client import MonumentaClient

BASE_URL = "https://api.playmonumenta.com"


@pytest.fixture
async def http_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=BASE_URL) as client:
        yield client


@pytest.fixture
def sleep_calls() -> list[float]:
    return []


@pytest.fixture
def fake_sleep(
    sleep_calls: list[float],
) -> Callable[[float], Awaitable[None]]:
    async def sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    return sleep


async def test_list_objectives_success(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{BASE_URL}/leaderboards").mock(
            return_value=httpx.Response(
                200,
                json=[
                    {
                        "objective": "Zenith",
                        "displayName": "Zenith",
                        "category": "Strikes",
                    },
                    {
                        "objective": "Aurora",
                        "displayName": "Aurora",
                        "category": "Strikes",
                    },
                ],
            )
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        objectives = await client.list_objectives()

    assert objectives == (
        ObjectiveInfo(
            objective="Zenith", display_name="Zenith", category="Strikes"
        ),
        ObjectiveInfo(
            objective="Aurora", display_name="Aurora", category="Strikes"
        ),
    )


async def test_get_leaderboard_page_success(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(
            f"{BASE_URL}/leaderboards/Zenith",
            params={"page": 2, "limit": 50},
        ).mock(
            return_value=httpx.Response(
                200,
                json={
                    "objective": "Zenith",
                    "displayName": "Zenith",
                    "category": "Strikes",
                    "page": 2,
                    "limit": 50,
                    "total": 120,
                    "scores": [
                        {"name": "Alice", "score": 100, "rank": 51},
                        {"name": "Bob", "score": 90, "rank": 52},
                    ],
                },
            )
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        page = await client.get_leaderboard_page("Zenith", 2, 50)

    assert route.call_count == 1
    assert page == LeaderboardPage(
        objective="Zenith",
        display_name="Zenith",
        category="Strikes",
        page=2,
        limit=50,
        total=120,
        scores=(
            LeaderboardScore(name="Alice", score=100, rank=51),
            LeaderboardScore(name="Bob", score=90, rank=52),
        ),
    )


async def test_get_advancement_definitions_success(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{BASE_URL}/advancements").mock(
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
        client = MonumentaClient(http_client, sleep=fake_sleep)
        definitions = await client.get_advancement_definitions()

    assert definitions == (
        AdvancementDefinition(id="DataVersion", limited_edition=False),
        AdvancementDefinition(id="AdvA", limited_edition=False),
        AdvancementDefinition(id="AdvLimited", limited_edition=True),
    )


async def test_get_player_advancements_success(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{BASE_URL}/advancement/wucatgoty").mock(
            return_value=httpx.Response(
                200,
                json={
                    "DataVersion": 4,
                    "AdvA": {"criteria": "x", "done": True},
                    "AdvB": {"criteria": None, "done": False},
                },
            )
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        advancements = await client.get_player_advancements("wucatgoty")

    assert dict(advancements) == {"AdvA": True, "AdvB": False}


async def test_leaderboard_404_maps_to_not_found_without_retry(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
    sleep_calls: list[float],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(f"{BASE_URL}/leaderboards/DoesNotExist").mock(
            return_value=httpx.Response(404, json={"error": "not found"})
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        with pytest.raises(AppError) as exc_info:
            await client.get_leaderboard_page("DoesNotExist", 1, 50)

    error = exc_info.value
    assert error.error_code == "ERR_NOT_FOUND"
    assert error.status_code == 404
    assert route.call_count == 1
    assert sleep_calls == []


async def test_player_advancements_404_maps_to_player_not_found(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(f"{BASE_URL}/advancement/Ghost").mock(
            return_value=httpx.Response(404, json={"error": "not found"})
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        with pytest.raises(AppError) as exc_info:
            await client.get_player_advancements("Ghost")

    error = exc_info.value
    assert error.error_code == "ERR_PLAYER_NOT_FOUND"
    assert error.status_code == 404
    assert error.details == {"player": "Ghost"}
    assert route.call_count == 1


async def test_5xx_retries_three_attempts_then_upstream_unavailable(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
    sleep_calls: list[float],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(f"{BASE_URL}/leaderboards").mock(
            side_effect=[
                httpx.Response(503),
                httpx.Response(503),
                httpx.Response(503),
            ]
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        with pytest.raises(AppError) as exc_info:
            await client.list_objectives()

    error = exc_info.value
    assert error.error_code == "ERR_UPSTREAM_UNAVAILABLE"
    assert error.status_code == 502
    assert route.call_count == 3
    assert sleep_calls == [0.5, 1.0]


async def test_timeout_retries_then_upstream_timeout(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
    sleep_calls: list[float],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(f"{BASE_URL}/leaderboards").mock(
            side_effect=httpx.ReadTimeout("timed out")
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        with pytest.raises(AppError) as exc_info:
            await client.list_objectives()

    error = exc_info.value
    assert error.error_code == "ERR_UPSTREAM_TIMEOUT"
    assert error.status_code == 504
    assert route.call_count == 3
    assert sleep_calls == [0.5, 1.0]


async def test_4xx_no_retry(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
    sleep_calls: list[float],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(f"{BASE_URL}/leaderboards").mock(
            return_value=httpx.Response(400, json={"error": "bad request"})
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        with pytest.raises(AppError) as exc_info:
            await client.list_objectives()

    error = exc_info.value
    assert error.error_code == "ERR_UPSTREAM_UNAVAILABLE"
    assert error.details == {"status": 400}
    assert route.call_count == 1
    assert sleep_calls == []


async def test_429_maps_to_rate_limited_no_retry(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
    sleep_calls: list[float],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(f"{BASE_URL}/leaderboards").mock(
            return_value=httpx.Response(429, json={"error": "slow down"})
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        with pytest.raises(AppError) as exc_info:
            await client.list_objectives()

    error = exc_info.value
    assert error.error_code == "ERR_RATE_LIMITED"
    assert error.status_code == 429
    assert route.call_count == 1
    assert sleep_calls == []


async def test_retry_then_success(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
    sleep_calls: list[float],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(f"{BASE_URL}/leaderboards").mock(
            side_effect=[
                httpx.Response(503),
                httpx.Response(502),
                httpx.Response(
                    200,
                    json=[
                        {
                            "objective": "Zenith",
                            "displayName": "Zenith",
                            "category": "Strikes",
                        }
                    ],
                ),
            ]
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        objectives = await client.list_objectives()

    assert route.call_count == 3
    assert sleep_calls == [0.5, 1.0]
    assert objectives == (
        ObjectiveInfo(
            objective="Zenith", display_name="Zenith", category="Strikes"
        ),
    )


async def test_invalid_json_maps_to_upstream_unavailable(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{BASE_URL}/leaderboards").mock(
            return_value=httpx.Response(200, content=b"not json")
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        with pytest.raises(AppError) as exc_info:
            await client.list_objectives()

    assert exc_info.value.error_code == "ERR_UPSTREAM_UNAVAILABLE"


async def test_invalid_wire_shape_maps_to_upstream_unavailable(
    http_client: httpx.AsyncClient,
    fake_sleep: Callable[[float], Awaitable[None]],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{BASE_URL}/leaderboards").mock(
            return_value=httpx.Response(200, json={"not": "a list"})
        )
        client = MonumentaClient(http_client, sleep=fake_sleep)
        with pytest.raises(AppError) as exc_info:
            await client.list_objectives()

    assert exc_info.value.error_code == "ERR_UPSTREAM_UNAVAILABLE"
