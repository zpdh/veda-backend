from __future__ import annotations

import time
from collections.abc import Callable
from urllib.parse import quote

import httpx

from app.core.errors import (
    not_found,
    rate_limited,
    upstream_timeout,
    upstream_unavailable,
)

RATE_LIMIT_COOLDOWN_SECONDS = 30.0
NOT_FOUND_TTL_SECONDS = 600.0
MAX_MISSING_ENTRIES = 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_HEAD_BYTES = 512 * 1024


class PlayerHeadClient:
    """PlayerHeadProvider backed by minotar.net 2D head renders."""

    def __init__(
        self,
        http_client: httpx.AsyncClient,
        *,
        base_url: str = "https://minotar.net",
        size: int = 64,
        clock: Callable[[], float] = time.monotonic,
        rate_limit_cooldown_seconds: float = RATE_LIMIT_COOLDOWN_SECONDS,
        not_found_ttl_seconds: float = NOT_FOUND_TTL_SECONDS,
    ) -> None:
        self._http = http_client
        self._base_url = base_url.rstrip("/")
        self._size = size
        self._clock = clock
        self._rate_limit_cooldown_seconds = rate_limit_cooldown_seconds
        self._not_found_ttl_seconds = not_found_ttl_seconds
        self._cooldown_until: float | None = None
        self._missing_until: dict[str, float] = {}

    async def get_head(self, player: str) -> bytes:
        now = self._clock()
        if (
            self._cooldown_until is not None
            and now < self._cooldown_until
        ):
            raise rate_limited(
                "Player head provider is rate limited.",
                {"status": 429},
                retry_after_seconds=self._cooldown_until - now,
            )
        missing_key = player.lower()
        missing_until = self._missing_until.get(missing_key)
        if missing_until is not None:
            if now < missing_until:
                raise not_found(f"Player head for '{player}' not found.")
            self._missing_until.pop(missing_key, None)

        url = (
            f"{self._base_url}/helm/{quote(player, safe='')}/{self._size}.png"
        )
        try:
            response = await self._http.get(url)
        except httpx.TimeoutException as exc:
            raise upstream_timeout(
                "Player head provider timed out."
            ) from exc
        except httpx.TransportError as exc:
            raise upstream_unavailable(
                "Player head provider is unavailable."
            ) from exc

        if response.status_code == 429:
            self._cooldown_until = now + self._rate_limit_cooldown_seconds
            raise rate_limited(
                "Player head provider rate limited the request.",
                {"status": 429},
                retry_after_seconds=self._rate_limit_cooldown_seconds,
            )
        if response.status_code == 404:
            self._remember_missing(missing_key, now)
            raise not_found(f"Player head for '{player}' not found.")
        if response.status_code >= 400:
            raise upstream_unavailable(
                "Player head provider returned an error.",
                {"status": response.status_code},
            )
        content_type = response.headers.get("content-type", "")
        if not content_type.startswith("image/png"):
            raise upstream_unavailable(
                "Player head provider returned a non-PNG response."
            )
        content = response.content
        if (
            len(content) > MAX_HEAD_BYTES
            or not content.startswith(PNG_SIGNATURE)
        ):
            raise upstream_unavailable(
                "Player head provider returned an invalid image."
            )
        return content

    def _remember_missing(self, key: str, now: float) -> None:
        if len(self._missing_until) >= MAX_MISSING_ENTRIES:
            expired = [
                entry
                for entry, expires_at in self._missing_until.items()
                if expires_at <= now
            ]
            for entry in expired:
                self._missing_until.pop(entry, None)
            while len(self._missing_until) >= MAX_MISSING_ENTRIES:
                self._missing_until.pop(next(iter(self._missing_until)))
        self._missing_until[key] = now + self._not_found_ttl_seconds
