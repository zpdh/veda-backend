from __future__ import annotations

import gzip
import json
from pathlib import Path

from app.domain.models import (
    LeaderboardScore,
    PlayerEntry,
    PlayerProfile,
    Snapshot,
    SnapshotObjective,
    WeightEntry,
)
from app.snapshot.store import FileSnapshotStore


def _snapshot(generated_at: str) -> Snapshot:
    return Snapshot(
        generated_at=generated_at,
        objectives=(
            SnapshotObjective(
                objective="Zenith",
                display_name="Zenith",
                category="Combat",
                weighted=True,
                total=2,
                entries=(
                    LeaderboardScore("Alice", 500, 1),
                    LeaderboardScore("Bob", 100, 2),
                ),
            ),
        ),
        weight_leaderboard=(
            WeightEntry(rank=1, player="Alice", weight=1291.9988081494862),
            WeightEntry(rank=2, player="Bob", weight=10.5),
        ),
        players={
            "alice": PlayerProfile(
                player="Alice",
                weight=1291.9988081494862,
                weight_rank=1,
                total_entries=1,
                entries=(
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
            "bob": PlayerProfile(
                player="Bob",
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
        },
    )


async def test_write_creates_gzip_snapshot_and_pointer_and_roundtrips(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "nested" / "snapshots"
    store = FileSnapshotStore(directory)
    snapshot = _snapshot("2026-12-18T12:00:00+00:00")

    path_str = await store.write(snapshot)
    path = Path(path_str)

    assert path.parent == directory
    assert path.name.startswith("snapshot-")
    assert path.name.endswith(".json.gz")
    pointer = directory / "latest"
    assert pointer.read_text(encoding="utf-8").strip() == path.name

    with gzip.open(path, "rt", encoding="utf-8") as handle:
        raw = json.load(handle)
    assert set(raw) == {"generatedAt", "objectives", "weightLeaderboard", "players"}
    assert raw["generatedAt"] == "2026-12-18T12:00:00+00:00"
    objective_json = raw["objectives"][0]
    assert set(objective_json) == {
        "objective",
        "displayName",
        "category",
        "weighted",
        "total",
        "entries",
    }
    assert set(objective_json["entries"][0]) == {"name", "score", "rank"}
    assert set(raw["weightLeaderboard"][0]) == {"rank", "player", "weight"}
    player_json = raw["players"]["alice"]
    assert set(player_json) == {
        "player",
        "weight",
        "weightRank",
        "totalEntries",
        "entries",
    }
    assert set(player_json["entries"][0]) == {
        "objective",
        "displayName",
        "category",
        "score",
        "rank",
        "total",
        "weighted",
    }

    reader = FileSnapshotStore(directory)
    loaded = await reader.load()
    assert loaded == snapshot


async def test_prune_keeps_newest_files_and_pointer_target(
    tmp_path: Path,
) -> None:
    store = FileSnapshotStore(tmp_path, keep=2)
    paths: list[Path] = []
    for index in range(4):
        snapshot = _snapshot(f"2026-12-18T12:00:0{index}+00:00")
        paths.append(Path(await store.write(snapshot)))

    files = sorted(path.name for path in tmp_path.glob("snapshot-*.json.gz"))
    assert len(files) == 2
    assert files == sorted([paths[2].name, paths[3].name])
    pointer_name = (tmp_path / "latest").read_text(encoding="utf-8").strip()
    assert pointer_name == paths[3].name
    assert paths[3].exists()
    assert not paths[0].exists()
    assert not paths[1].exists()


async def test_load_returns_none_when_pointer_missing(tmp_path: Path) -> None:
    store = FileSnapshotStore(tmp_path)
    assert await store.load() is None
    assert await store.get_current() is None


async def test_load_returns_none_for_corrupt_pointer_or_snapshot(
    tmp_path: Path,
) -> None:
    pointer = tmp_path / "latest"

    pointer.write_text("missing.json.gz\n", encoding="utf-8")
    assert await FileSnapshotStore(tmp_path).load() is None

    (tmp_path / "snapshot-bad.json.gz").write_bytes(b"not gzip")
    pointer.write_text("snapshot-bad.json.gz\n", encoding="utf-8")
    assert await FileSnapshotStore(tmp_path).load() is None

    with gzip.open(
        tmp_path / "snapshot-json.json.gz", "wt", encoding="utf-8"
    ) as handle:
        handle.write("not json")
    pointer.write_text("snapshot-json.json.gz\n", encoding="utf-8")
    assert await FileSnapshotStore(tmp_path).load() is None

    with gzip.open(
        tmp_path / "snapshot-shape.json.gz", "wt", encoding="utf-8"
    ) as handle:
        json.dump({"generatedAt": 123}, handle)
    pointer.write_text("snapshot-shape.json.gz\n", encoding="utf-8")
    assert await FileSnapshotStore(tmp_path).load() is None

    pointer.write_text("../escape.json.gz\n", encoding="utf-8")
    assert await FileSnapshotStore(tmp_path).load() is None

    pointer.write_text("\n", encoding="utf-8")
    assert await FileSnapshotStore(tmp_path).load() is None


async def test_hot_reload_swaps_snapshot_and_keeps_previous_on_corrupt(
    tmp_path: Path,
) -> None:
    snapshot_a = _snapshot("2026-12-18T12:00:00+00:00")
    snapshot_b = _snapshot("2026-12-18T12:05:00+00:00")
    snapshot_c = _snapshot("2026-12-18T12:10:00+00:00")

    await FileSnapshotStore(tmp_path).write(snapshot_a)
    reader = FileSnapshotStore(tmp_path)
    assert await reader.load() == snapshot_a

    await FileSnapshotStore(tmp_path).write(snapshot_b)
    assert await reader.get_current() == snapshot_b
    assert await reader.reload_if_changed() == snapshot_b

    path_c = Path(await FileSnapshotStore(tmp_path).write(snapshot_c))
    path_c.write_bytes(b"corrupt")
    # Pointer now points at corrupt C; keep the previous valid snapshot B.
    assert await reader.get_current() == snapshot_b
    assert await reader.get_current() == snapshot_b

    (tmp_path / "latest").unlink()
    assert await reader.get_current() is None
