from __future__ import annotations

import asyncio

import pytest

from app.core.cache import AsyncTTLCache


async def test_fresh_hit_does_not_call_loader() -> None:
    cache = AsyncTTLCache()
    calls = 0

    async def loader() -> str:
        nonlocal calls
        calls += 1
        return "value"

    assert await cache.get_or_set("key", 60.0, loader) == "value"
    assert await cache.get_or_set("key", 60.0, loader) == "value"
    assert calls == 1


async def test_expiry_triggers_refresh() -> None:
    cache = AsyncTTLCache()
    calls = 0

    async def loader() -> int:
        nonlocal calls
        calls += 1
        return calls

    assert await cache.get_or_set("key", 0.05, loader) == 1
    await asyncio.sleep(0.08)
    assert await cache.get_or_set("key", 0.05, loader) == 2
    assert calls == 2


async def test_single_flight_shared_loader_call() -> None:
    cache = AsyncTTLCache()
    calls = 0

    async def loader() -> str:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return "shared"

    results = await asyncio.gather(
        *(cache.get_or_set("key", 60.0, loader) for _ in range(5))
    )

    assert results == ["shared"] * 5
    assert calls == 1


async def test_stale_if_error_returns_stale_value() -> None:
    cache = AsyncTTLCache()
    calls = 0

    async def good_loader() -> str:
        nonlocal calls
        calls += 1
        return f"v{calls}"

    assert await cache.get_or_set("key", 0.05, good_loader) == "v1"
    await asyncio.sleep(0.08)

    async def failing_loader() -> str:
        raise RuntimeError("upstream down")

    assert await cache.get_or_set("key", 0.05, failing_loader) == "v1"

    # After a failed refresh the stale value is still served until a refresh works.
    assert await cache.get_or_set("key", 0.05, good_loader) == "v2"


async def test_error_propagates_without_stale_value() -> None:
    cache = AsyncTTLCache()

    async def failing_loader() -> str:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        await cache.get_or_set("key", 60.0, failing_loader)


async def test_failed_load_does_not_keep_slot() -> None:
    cache = AsyncTTLCache()

    async def failing_loader() -> str:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        await cache.get_or_set("key", 60.0, failing_loader)

    assert len(cache._slots) == 0


async def test_entries_are_bounded_and_evict_oldest() -> None:
    cache = AsyncTTLCache(max_entries=2)
    calls: list[str] = []

    def loader_for(name: str):
        async def loader() -> str:
            calls.append(name)
            return name

        return loader

    assert await cache.get_or_set("a", 60.0, loader_for("a")) == "a"
    assert await cache.get_or_set("b", 60.0, loader_for("b")) == "b"
    assert await cache.get_or_set("c", 60.0, loader_for("c")) == "c"
    assert await cache.get_or_set("a", 60.0, loader_for("a")) == "a"
    assert calls == ["a", "b", "c", "a"]
    assert len(cache._slots) == 2


async def test_different_keys_are_independent() -> None:
    cache = AsyncTTLCache()
    calls: list[str] = []

    async def loader_a() -> str:
        calls.append("a")
        return "A"

    async def loader_b() -> str:
        calls.append("b")
        return "B"

    assert await cache.get_or_set("a", 60.0, loader_a) == "A"
    assert await cache.get_or_set("b", 60.0, loader_b) == "B"
    assert await cache.get_or_set("a", 60.0, loader_a) == "A"
    assert calls == ["a", "b"]


async def test_clear_removes_entries() -> None:
    cache = AsyncTTLCache()
    calls = 0

    async def loader() -> str:
        nonlocal calls
        calls += 1
        return "value"

    assert await cache.get_or_set("key", 60.0, loader) == "value"
    await cache.clear()
    assert await cache.get_or_set("key", 60.0, loader) == "value"
    assert calls == 2
