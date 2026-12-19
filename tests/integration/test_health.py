from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI

from app.core.cache import AsyncTTLCache
from app.core.config import Settings
from app.core.errors import not_found
from app.main import create_app


@asynccontextmanager
async def _client_for(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        yield client


@pytest.fixture
def app(test_settings: Settings) -> FastAPI:
    return create_app(
        test_settings,
        gateway=None,
        cache=AsyncTTLCache(),
    )


async def test_healthz(app: FastAPI) -> None:
    async with _client_for(app) as client:
        response = await client.get("/api/v1/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers.get("x-request-id")
    assert response.headers.get("x-process-time")


async def test_healthz_echoes_request_id(app: FastAPI) -> None:
    async with _client_for(app) as client:
        response = await client.get(
            "/api/v1/healthz",
            headers={"X-Request-ID": "req-123"},
        )

    assert response.headers.get("x-request-id") == "req-123"


async def test_unknown_route_returns_error_envelope(app: FastAPI) -> None:
    async with _client_for(app) as client:
        response = await client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    body = response.json()
    assert body["errorCode"] == "ERR_NOT_FOUND"
    assert "message" in body
    assert body["details"] is None
    assert response.headers.get("x-request-id")


async def test_validation_error_returns_error_envelope(app: FastAPI) -> None:
    @app.get("/api/v1/test-validation")
    async def validation_probe(limit: int) -> dict[str, int]:
        return {"limit": limit}

    async with _client_for(app) as client:
        response = await client.get("/api/v1/test-validation")

    assert response.status_code == 422
    body = response.json()
    assert body["errorCode"] == "ERR_INVALID_REQUEST"
    assert body["message"] == "Invalid request."
    assert isinstance(body["details"]["errors"], list)


async def test_app_error_handler_envelope(app: FastAPI) -> None:
    @app.get("/api/v1/test-app-error")
    async def app_error_probe() -> None:
        raise not_found("Missing thing.", {"id": 42})

    async with _client_for(app) as client:
        response = await client.get("/api/v1/test-app-error")

    assert response.status_code == 404
    assert response.json() == {
        "errorCode": "ERR_NOT_FOUND",
        "message": "Missing thing.",
        "details": {"id": 42},
    }


async def test_cors_header_on_health(app: FastAPI) -> None:
    async with _client_for(app) as client:
        response = await client.get(
            "/api/v1/healthz",
            headers={"Origin": "https://example.com"},
        )

    assert response.headers.get("access-control-allow-origin") == "*"
