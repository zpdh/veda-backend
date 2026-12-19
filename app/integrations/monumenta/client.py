from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, cast
from urllib.parse import quote

import httpx
from pydantic import TypeAdapter, ValidationError

from app.core.errors import (
    AppError,
    not_found,
    player_not_found,
    rate_limited,
    upstream_timeout,
    upstream_unavailable,
)
from app.domain.advancements import AdvancementDefinition
from app.domain.models import LeaderboardPage, ObjectiveInfo
from app.integrations.monumenta.schemas import (
    AdvancementDefinitionWire,
    LeaderboardPageWire,
    ObjectiveWire,
    advancement_definitions_to_domain,
    leaderboard_page_wire_to_domain,
    objective_wire_to_domain,
    player_advancements_to_domain,
)

_OBJECTIVES_ADAPTER: TypeAdapter[list[ObjectiveWire]] = TypeAdapter(
    list[ObjectiveWire]
)
_DATA_VERSION_ID = "DataVersion"


class MonumentaClient:
    """Concrete MonumentaGateway adapter. Only place that knows upstream paths."""

    def __init__(
        self,
        http_client: httpx.AsyncClient,
        *,
        max_retries: int = 2,
        backoff_base: float = 0.5,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._http = http_client
        self._max_retries = max_retries
        self._backoff_base = backoff_base
        self._sleep = sleep

    async def list_objectives(self) -> tuple[ObjectiveInfo, ...]:
        data = await self._get_json(
            "/leaderboards",
            params=None,
            not_found_error=lambda: not_found("Leaderboards not found."),
        )
        try:
            wires = _OBJECTIVES_ADAPTER.validate_python(data)
        except ValidationError as exc:
            raise upstream_unavailable(
                "Invalid leaderboard list from upstream."
            ) from exc
        return tuple(objective_wire_to_domain(wire) for wire in wires)

    async def get_leaderboard_page(
        self, objective: str, page: int, limit: int
    ) -> LeaderboardPage:
        path = f"/leaderboards/{quote(objective, safe='')}"
        data = await self._get_json(
            path,
            params={"page": page, "limit": limit},
            not_found_error=lambda: not_found(
                f"Objective '{objective}' not found."
            ),
        )
        try:
            wire = LeaderboardPageWire.model_validate(data)
        except ValidationError as exc:
            raise upstream_unavailable(
                "Invalid leaderboard page from upstream."
            ) from exc
        return leaderboard_page_wire_to_domain(wire)

    async def get_advancement_definitions(
        self,
    ) -> tuple[AdvancementDefinition, ...]:
        data = await self._get_json(
            "/advancements",
            params=None,
            not_found_error=lambda: not_found("Advancements not found."),
        )
        if not isinstance(data, dict):
            raise upstream_unavailable(
                "Invalid advancement definitions from upstream."
            )

        wires: dict[str, AdvancementDefinitionWire] = {}
        for key, value in cast(dict[str, object], data).items():
            if isinstance(value, dict):
                try:
                    wires[key] = AdvancementDefinitionWire.model_validate(value)
                except ValidationError as exc:
                    raise upstream_unavailable(
                        "Invalid advancement definition from upstream."
                    ) from exc
            elif key == _DATA_VERSION_ID:
                wires[key] = AdvancementDefinitionWire(id=key)
            else:
                raise upstream_unavailable(
                    "Invalid advancement definition from upstream."
                )
        return advancement_definitions_to_domain(wires)

    async def get_player_advancements(self, player: str) -> Mapping[str, bool]:
        path = f"/advancement/{quote(player, safe='')}"
        data = await self._get_json(
            path,
            params=None,
            not_found_error=lambda: player_not_found(
                f"Player '{player}' not found.",
                {"player": player},
            ),
        )
        if not isinstance(data, dict):
            raise upstream_unavailable(
                "Invalid player advancements from upstream."
            )
        try:
            return player_advancements_to_domain(cast(dict[str, object], data))
        except ValidationError as exc:
            raise upstream_unavailable(
                "Invalid player advancements from upstream."
            ) from exc

    async def _get_json(
        self,
        path: str,
        *,
        params: dict[str, int] | None,
        not_found_error: Callable[[], AppError],
    ) -> Any:
        attempt = 0
        while True:
            try:
                response = await self._http.get(path, params=params)
            except httpx.TimeoutException as exc:
                if attempt < self._max_retries:
                    await self._sleep(self._backoff_base * (2**attempt))
                    attempt += 1
                    continue
                raise upstream_timeout(
                    "Upstream service timed out.",
                    {"attempts": attempt + 1},
                ) from exc
            except httpx.TransportError as exc:
                if attempt < self._max_retries:
                    await self._sleep(self._backoff_base * (2**attempt))
                    attempt += 1
                    continue
                raise upstream_unavailable(
                    "Upstream service is unavailable.",
                    {"attempts": attempt + 1},
                ) from exc

            status = response.status_code
            if status == 404:
                raise not_found_error()
            if status == 429:
                raise rate_limited(
                    "Upstream rate limit exceeded.",
                    {"status": status},
                )
            if 400 <= status < 500:
                raise upstream_unavailable(
                    "Upstream rejected the request.",
                    {"status": status},
                )
            if status >= 500:
                if attempt < self._max_retries:
                    await self._sleep(self._backoff_base * (2**attempt))
                    attempt += 1
                    continue
                raise upstream_unavailable(
                    "Upstream service is unavailable.",
                    {"status": status},
                )
            if not 200 <= status < 300:
                raise upstream_unavailable(
                    "Unexpected response from upstream.",
                    {"status": status},
                )

            try:
                return response.json()
            except ValueError as exc:
                raise upstream_unavailable(
                    "Upstream returned invalid JSON."
                ) from exc
