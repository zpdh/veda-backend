from __future__ import annotations

import gzip
import json
import logging
import os
import tempfile
import zlib
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

from app.domain.models import (
    LeaderboardScore,
    PlayerEntry,
    PlayerProfile,
    Snapshot,
    SnapshotObjective,
    WeightEntry,
)

logger = logging.getLogger(__name__)

_POINTER_FILENAME = "latest"
_SNAPSHOT_PREFIX = "snapshot-"
_SNAPSHOT_SUFFIX = ".json.gz"
_TIMESTAMP_FORMAT = "%Y%m%dT%H%M%S%fZ"

_LOAD_ERRORS = (OSError, EOFError, zlib.error, ValueError)


def snapshot_to_dict(snapshot: Snapshot) -> dict[str, object]:
    return {
        "generatedAt": snapshot.generated_at,
        "objectives": [
            {
                "objective": objective.objective,
                "displayName": objective.display_name,
                "category": objective.category,
                "weighted": objective.weighted,
                "total": objective.total,
                "entries": [
                    {
                        "name": entry.name,
                        "score": entry.score,
                        "rank": entry.rank,
                    }
                    for entry in objective.entries
                ],
            }
            for objective in snapshot.objectives
        ],
        "weightLeaderboard": [
            {
                "rank": entry.rank,
                "player": entry.player,
                "weight": entry.weight,
            }
            for entry in snapshot.weight_leaderboard
        ],
        "players": {
            key: {
                "player": profile.player,
                "weight": profile.weight,
                "weightRank": profile.weight_rank,
                "totalEntries": profile.total_entries,
                "entries": [
                    {
                        "objective": entry.objective,
                        "displayName": entry.display_name,
                        "category": entry.category,
                        "score": entry.score,
                        "rank": entry.rank,
                        "total": entry.total,
                        "weighted": entry.weighted,
                    }
                    for entry in profile.entries
                ],
            }
            for key, profile in snapshot.players.items()
        },
    }


def snapshot_from_dict(raw: object) -> Snapshot:
    data = _require_mapping(raw, "snapshot")
    objectives_raw = _require_list(data.get("objectives"), "objectives")
    objectives = tuple(_objective_from_dict(item) for item in objectives_raw)

    weight_raw = _require_list(data.get("weightLeaderboard"), "weightLeaderboard")
    weight_leaderboard = tuple(_weight_entry_from_dict(item) for item in weight_raw)

    players_raw = _require_mapping(data.get("players"), "players")
    players: dict[str, PlayerProfile] = {}
    for key, value in players_raw.items():
        if not isinstance(key, str):
            raise ValueError("Snapshot player key must be a string.")  # noqa: TRY004
        players[key] = _profile_from_dict(value)

    return Snapshot(
        generated_at=_require_str(data.get("generatedAt"), "generatedAt"),
        objectives=objectives,
        weight_leaderboard=weight_leaderboard,
        players=players,
    )


def _objective_from_dict(raw: object) -> SnapshotObjective:
    data = _require_mapping(raw, "objective")
    entries_raw = _require_list(data.get("entries"), "objective.entries")
    return SnapshotObjective(
        objective=_require_str(data.get("objective"), "objective.objective"),
        display_name=_require_str(data.get("displayName"), "objective.displayName"),
        category=_require_str(data.get("category"), "objective.category"),
        weighted=_require_bool(data.get("weighted"), "objective.weighted"),
        total=_require_int(data.get("total"), "objective.total"),
        entries=tuple(_score_from_dict(item) for item in entries_raw),
    )


def _score_from_dict(raw: object) -> LeaderboardScore:
    data = _require_mapping(raw, "entry")
    return LeaderboardScore(
        name=_require_str(data.get("name"), "entry.name"),
        score=_require_int(data.get("score"), "entry.score"),
        rank=_require_int(data.get("rank"), "entry.rank"),
    )


def _weight_entry_from_dict(raw: object) -> WeightEntry:
    data = _require_mapping(raw, "weightLeaderboard entry")
    return WeightEntry(
        rank=_require_int(data.get("rank"), "weightLeaderboard.rank"),
        player=_require_str(data.get("player"), "weightLeaderboard.player"),
        weight=_require_number(data.get("weight"), "weightLeaderboard.weight"),
    )


def _profile_from_dict(raw: object) -> PlayerProfile:
    data = _require_mapping(raw, "player")
    entries_raw = _require_list(data.get("entries"), "player.entries")
    return PlayerProfile(
        player=_require_str(data.get("player"), "player.player"),
        weight=_require_number(data.get("weight"), "player.weight"),
        weight_rank=_optional_int(data.get("weightRank"), "player.weightRank"),
        total_entries=_require_int(data.get("totalEntries"), "player.totalEntries"),
        entries=tuple(_player_entry_from_dict(item) for item in entries_raw),
    )


def _player_entry_from_dict(raw: object) -> PlayerEntry:
    data = _require_mapping(raw, "player entry")
    return PlayerEntry(
        objective=_require_str(data.get("objective"), "playerEntry.objective"),
        display_name=_require_str(data.get("displayName"), "playerEntry.displayName"),
        category=_require_str(data.get("category"), "playerEntry.category"),
        score=_require_int(data.get("score"), "playerEntry.score"),
        rank=_require_int(data.get("rank"), "playerEntry.rank"),
        total=_require_int(data.get("total"), "playerEntry.total"),
        weighted=_require_bool(data.get("weighted"), "playerEntry.weighted"),
    )


def _require_mapping(value: object, field: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"Snapshot field '{field}' must be a JSON object.")  # noqa: TRY004
    return cast(dict[str, object], value)


def _require_list(value: object, field: str) -> list[object]:
    if not isinstance(value, list):
        raise ValueError(f"Snapshot field '{field}' must be a JSON array.")  # noqa: TRY004
    return cast(list[object], value)


def _require_str(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Snapshot field '{field}' must be a string.")  # noqa: TRY004
    return value


def _require_bool(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"Snapshot field '{field}' must be a boolean.")  # noqa: TRY004
    return value


def _require_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Snapshot field '{field}' must be an integer.")  # noqa: TRY004
    return value


def _optional_int(value: object, field: str) -> int | None:
    if value is None:
        return None
    return _require_int(value, field)


def _require_number(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Snapshot field '{field}' must be a number.")  # noqa: TRY004
    return float(value)


class FileSnapshotStore:
    """File-backed SnapshotStore with atomic writes and pointer hot reload."""

    def __init__(self, directory: str | Path, *, keep: int = 3) -> None:
        self._directory = Path(directory)
        self._keep = max(1, keep)
        self._snapshot: Snapshot | None = None
        self._seen_pointer: str | None = None
        self._initialized = False

    async def write(self, snapshot: Snapshot) -> str:
        self._directory.mkdir(parents=True, exist_ok=True)
        filename = self._next_snapshot_filename()
        final_path = self._directory / filename
        payload = json.dumps(
            snapshot_to_dict(snapshot),
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

        tmp_path = self._write_temp_file(payload, prefix=".snapshot-")
        try:
            os.replace(tmp_path, final_path)
        except BaseException:
            with suppress(OSError):
                tmp_path.unlink()
            raise

        self._write_pointer(filename)
        self._prune(filename)
        return str(final_path)

    async def load(self) -> Snapshot | None:
        self._initialized = True
        pointer_name = self._read_pointer()
        if pointer_name is None:
            self._snapshot = None
            self._seen_pointer = None
            return None

        try:
            snapshot = self._load_snapshot_file(pointer_name)
        except _LOAD_ERRORS as exc:
            logger.warning("Could not load snapshot %s: %s", pointer_name, exc)
            self._snapshot = None
            self._seen_pointer = pointer_name
            return None

        self._snapshot = snapshot
        self._seen_pointer = pointer_name
        return snapshot

    async def get_current(self) -> Snapshot | None:
        if not self._initialized:
            return await self.load()

        pointer_name = self._read_pointer()
        if pointer_name == self._seen_pointer:
            return self._snapshot

        if pointer_name is None:
            self._snapshot = None
            self._seen_pointer = None
            return None

        try:
            snapshot = self._load_snapshot_file(pointer_name)
        except _LOAD_ERRORS as exc:
            logger.warning(
                "Could not reload snapshot %s: %s; keeping previous snapshot.",
                pointer_name,
                exc,
            )
            self._seen_pointer = pointer_name
            return self._snapshot

        self._snapshot = snapshot
        self._seen_pointer = pointer_name
        return snapshot

    async def reload_if_changed(self) -> Snapshot | None:
        return await self.get_current()

    def _next_snapshot_filename(self) -> str:
        stamp = datetime.now(UTC)
        while True:
            filename = (
                f"{_SNAPSHOT_PREFIX}"
                f"{stamp.strftime(_TIMESTAMP_FORMAT)}"
                f"{_SNAPSHOT_SUFFIX}"
            )
            if not (self._directory / filename).exists():
                return filename
            stamp += timedelta(microseconds=1)

    def _write_temp_file(self, payload: bytes, *, prefix: str) -> Path:
        fd, tmp_name = tempfile.mkstemp(
            dir=self._directory,
            prefix=prefix,
            suffix=".tmp",
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as raw_file:
                with gzip.GzipFile(fileobj=raw_file, mode="wb") as gz_file:
                    gz_file.write(payload)
                raw_file.flush()
                os.fsync(raw_file.fileno())
        except BaseException:
            with suppress(OSError):
                tmp_path.unlink()
            raise
        return tmp_path

    def _write_pointer(self, filename: str) -> None:
        pointer_path = self._directory / _POINTER_FILENAME
        fd, tmp_name = tempfile.mkstemp(
            dir=self._directory,
            prefix=".latest-",
            suffix=".tmp",
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(f"{filename}\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, pointer_path)
        except BaseException:
            with suppress(OSError):
                tmp_path.unlink()
            raise

    def _prune(self, current_filename: str) -> None:
        files = sorted(
            (
                path
                for path in self._directory.iterdir()
                if path.is_file()
                and path.name.startswith(_SNAPSHOT_PREFIX)
                and path.name.endswith(_SNAPSHOT_SUFFIX)
            ),
            key=lambda path: path.name,
        )
        excess = len(files) - self._keep
        if excess <= 0:
            return
        for path in files[:excess]:
            if path.name == current_filename:
                continue
            try:
                path.unlink()
            except OSError as exc:
                logger.warning("Could not prune snapshot %s: %s", path, exc)

    def _read_pointer(self) -> str | None:
        pointer_path = self._directory / _POINTER_FILENAME
        try:
            content = pointer_path.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            return None
        return content or None

    def _resolve_pointer(self, pointer_name: str) -> Path:
        candidate = Path(pointer_name)
        if (
            candidate.name != pointer_name
            or pointer_name in {"", ".", ".."}
        ):
            raise ValueError(f"Invalid snapshot pointer target: {pointer_name!r}")
        return self._directory / candidate

    def _load_snapshot_file(self, pointer_name: str) -> Snapshot:
        path = self._resolve_pointer(pointer_name)
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            raw: object = json.load(handle)
        return snapshot_from_dict(raw)
