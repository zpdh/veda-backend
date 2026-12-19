from __future__ import annotations

import httpx
import pytest
import respx

from app.core.errors import AppError
from app.integrations.minecraft.head import PlayerHeadClient

BASE_URL = "https://minotar.net"
PNG = b"\x89PNG\r\n\x1a\nhead"


async def test_get_head_returns_png() -> None:
    async with httpx.AsyncClient() as http:
        with respx.mock(assert_all_called=False) as mock:
            route = mock.get(f"{BASE_URL}/helm/Alice/64.png").mock(
                return_value=httpx.Response(
                    200,
                    content=PNG,
                    headers={"content-type": "image/png"},
                )
            )
            client = PlayerHeadClient(http)
            image = await client.get_head("Alice")

    assert image == PNG
    assert route.called


async def test_get_head_encodes_player_name() -> None:
    async with httpx.AsyncClient() as http:
        with respx.mock(assert_all_called=False) as mock:
            route = mock.get(f"{BASE_URL}/helm/A%20B/64.png").mock(
                return_value=httpx.Response(
                    200,
                    content=PNG,
                    headers={"content-type": "image/png"},
                )
            )
            client = PlayerHeadClient(http)
            image = await client.get_head("A B")

    assert image == PNG
    assert route.called


async def test_get_head_maps_not_found() -> None:
    async with httpx.AsyncClient() as http:
        with respx.mock(assert_all_called=False) as mock:
            mock.get(f"{BASE_URL}/helm/Alice/64.png").mock(
                return_value=httpx.Response(404)
            )
            client = PlayerHeadClient(http)
            with pytest.raises(AppError) as exc_info:
                await client.get_head("Alice")

    assert exc_info.value.status_code == 404


async def test_get_head_rejects_non_image_response() -> None:
    async with httpx.AsyncClient() as http:
        with respx.mock(assert_all_called=False) as mock:
            mock.get(f"{BASE_URL}/helm/Alice/64.png").mock(
                return_value=httpx.Response(
                    200,
                    text="<html>blocked</html>",
                    headers={"content-type": "text/html"},
                )
            )
            client = PlayerHeadClient(http)
            with pytest.raises(AppError) as exc_info:
                await client.get_head("Alice")

    assert exc_info.value.status_code == 502


async def test_get_head_rejects_non_png_image() -> None:
    async with httpx.AsyncClient() as http:
        with respx.mock(assert_all_called=False) as mock:
            mock.get(f"{BASE_URL}/helm/Alice/64.png").mock(
                return_value=httpx.Response(
                    200,
                    content=b"<svg></svg>",
                    headers={"content-type": "image/svg+xml"},
                )
            )
            client = PlayerHeadClient(http)
            with pytest.raises(AppError) as exc_info:
                await client.get_head("Alice")

    assert exc_info.value.status_code == 502


async def test_get_head_rejects_invalid_png_payload() -> None:
    async with httpx.AsyncClient() as http:
        with respx.mock(assert_all_called=False) as mock:
            mock.get(f"{BASE_URL}/helm/Alice/64.png").mock(
                return_value=httpx.Response(
                    200,
                    content=b"not-a-png",
                    headers={"content-type": "image/png"},
                )
            )
            client = PlayerHeadClient(http)
            with pytest.raises(AppError) as exc_info:
                await client.get_head("Alice")

    assert exc_info.value.status_code == 502


async def test_get_head_backs_off_after_rate_limit() -> None:
    now = 0.0

    def clock() -> float:
        return now

    async with httpx.AsyncClient() as http:
        with respx.mock(assert_all_called=False) as mock:
            route = mock.get(f"{BASE_URL}/helm/Alice/64.png").mock(
                return_value=httpx.Response(429)
            )
            client = PlayerHeadClient(
                http,
                clock=clock,
                rate_limit_cooldown_seconds=30.0,
            )
            with pytest.raises(AppError) as first:
                await client.get_head("Alice")
            assert first.value.status_code == 429
            assert first.value.error_code == "ERR_RATE_LIMITED"
            assert first.value.headers == {"Retry-After": "30"}
            assert route.call_count == 1

            now = 10.0
            with pytest.raises(AppError) as second:
                await client.get_head("Alice")
            assert second.value.status_code == 429
            assert second.value.headers == {"Retry-After": "20"}
            assert route.call_count == 1

            now = 31.0
            route.mock(
                return_value=httpx.Response(
                    200,
                    content=PNG,
                    headers={"content-type": "image/png"},
                )
            )
            assert await client.get_head("Alice") == PNG
            assert route.call_count == 2


async def test_get_head_caches_not_found() -> None:
    now = 0.0

    def clock() -> float:
        return now

    async with httpx.AsyncClient() as http:
        with respx.mock(assert_all_called=False) as mock:
            route = mock.get(f"{BASE_URL}/helm/Alice/64.png").mock(
                return_value=httpx.Response(404)
            )
            client = PlayerHeadClient(
                http,
                clock=clock,
                not_found_ttl_seconds=60.0,
            )
            with pytest.raises(AppError) as first:
                await client.get_head("Alice")
            assert first.value.status_code == 404
            assert route.call_count == 1

            now = 30.0
            with pytest.raises(AppError) as second:
                await client.get_head("alice")
            assert second.value.status_code == 404
            assert route.call_count == 1

            now = 61.0
            route.mock(
                return_value=httpx.Response(
                    200,
                    content=PNG,
                    headers={"content-type": "image/png"},
                )
            )
            assert await client.get_head("Alice") == PNG
            assert route.call_count == 2
