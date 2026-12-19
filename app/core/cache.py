from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar, cast

T = TypeVar("T")

_MISSING = object()

DEFAULT_MAX_ENTRIES = 4096


@dataclass(slots=True)
class _Slot:
    value: object = _MISSING
    has_value: bool = False
    expires_at: float = 0.0
    task: asyncio.Task[object] | None = None


class AsyncTTLCache:
    """In-memory async TTL cache with single-flight and stale-if-error.

    Concurrent misses for the same key share a single loader call. Expired
    entries are kept so that a failed refresh can still serve the stale value;
    if no stale value exists, the loader exception propagates to all waiters.
    The number of entries is bounded; failed loads do not leave slots behind.
    """

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        *,
        max_entries: int = DEFAULT_MAX_ENTRIES,
    ) -> None:
        self._clock = clock
        self._max_entries = max(1, max_entries)
        self._slots: dict[str, _Slot] = {}

    async def get_or_set(
        self,
        key: str,
        ttl_seconds: float,
        loader: Callable[[], Awaitable[T]],
    ) -> T:
        slot = self._slots.get(key)
        if slot is None:
            self._evict_if_needed(self._clock())
            slot = _Slot()
            self._slots[key] = slot

        now = self._clock()
        if slot.has_value and now < slot.expires_at:
            return cast(T, slot.value)

        if slot.task is not None and not slot.task.done():
            return cast(T, await self._await_refresh(slot))

        task = asyncio.create_task(self._load(key, slot, ttl_seconds, loader))
        task.add_done_callback(_consume_exception)
        slot.task = task
        return cast(T, await self._await_refresh(slot))

    async def _await_refresh(self, slot: _Slot) -> object:
        assert slot.task is not None
        try:
            value = await asyncio.shield(slot.task)
        except Exception:
            if slot.has_value:
                return slot.value
            raise
        return value

    async def _load(
        self,
        key: str,
        slot: _Slot,
        ttl_seconds: float,
        loader: Callable[[], Awaitable[T]],
    ) -> object:
        current = asyncio.current_task()
        try:
            value = await loader()
        except BaseException:
            if slot.task is current:
                slot.task = None
                if not slot.has_value and self._slots.get(key) is slot:
                    self._slots.pop(key, None)
            raise
        slot.value = value
        slot.has_value = True
        slot.expires_at = self._clock() + ttl_seconds
        if slot.task is current:
            slot.task = None
        return value

    def _evict_if_needed(self, now: float) -> None:
        if len(self._slots) < self._max_entries:
            return
        for key, slot in list(self._slots.items()):
            if len(self._slots) < self._max_entries:
                return
            if slot.task is not None and not slot.task.done():
                continue
            if not slot.has_value or now >= slot.expires_at:
                self._slots.pop(key, None)
        for key, slot in list(self._slots.items()):
            if len(self._slots) < self._max_entries:
                return
            if slot.task is None or slot.task.done():
                self._slots.pop(key, None)

    async def clear(self) -> None:
        tasks = [
            slot.task
            for slot in self._slots.values()
            if slot.task is not None and not slot.task.done()
        ]
        self._slots.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def _consume_exception(task: asyncio.Task[object]) -> None:
    if not task.cancelled():
        task.exception()
