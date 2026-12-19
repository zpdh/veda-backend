from __future__ import annotations

import os
import time
from pathlib import Path

from app.features.players.head_store import FilePlayerHeadStore


async def test_store_round_trip_and_ttl(tmp_path: Path) -> None:
    now = time.time()
    store = FilePlayerHeadStore(tmp_path, clock=lambda: now)

    assert await store.get("player-head:alice") is None
    await store.set("player-head:alice", b"image")

    assert await store.get("player-head:alice", max_age_seconds=60) == b"image"
    assert await store.get("player-head:alice") == b"image"

    now += 61.0
    assert await store.get("player-head:alice", max_age_seconds=60) is None
    assert await store.get("player-head:alice") == b"image"


async def test_store_hashes_keys_and_stays_inside_directory(tmp_path: Path) -> None:
    store = FilePlayerHeadStore(tmp_path)
    await store.set("../escape/../../player", b"image")

    files = list(tmp_path.iterdir())
    assert len(files) == 1
    assert files[0].suffix == ".png"
    assert files[0].parent == tmp_path


async def test_store_prunes_oldest_files_when_over_limit(tmp_path: Path) -> None:
    store = FilePlayerHeadStore(tmp_path, max_files=3)
    base = time.time() - 1000
    for index in range(5):
        key = f"player-head:p{index}"
        await store.set(key, f"image-{index}".encode())
        path = store._path_for(key)
        os.utime(path, (base + index, base + index))

    assert not store._path_for("player-head:p0").exists()
    assert not store._path_for("player-head:p1").exists()
    for index in range(2, 5):
        assert store._path_for(f"player-head:p{index}").exists()
    assert await store.get("player-head:p4") == b"image-4"
