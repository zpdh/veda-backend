from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ObjectiveInfo:
    objective: str
    display_name: str
    category: str


@dataclass(frozen=True, slots=True)
class ObjectiveSummary:
    objective: str
    display_name: str
    category: str
    weighted: bool


@dataclass(frozen=True, slots=True)
class LeaderboardScore:
    name: str
    score: int
    rank: int


@dataclass(frozen=True, slots=True)
class LeaderboardPage:
    objective: str
    display_name: str
    category: str
    page: int
    limit: int
    total: int
    scores: tuple[LeaderboardScore, ...]


@dataclass(frozen=True, slots=True)
class SnapshotObjective:
    objective: str
    display_name: str
    category: str
    weighted: bool
    total: int
    entries: tuple[LeaderboardScore, ...]


@dataclass(frozen=True, slots=True)
class WeightEntry:
    rank: int
    player: str
    weight: float


@dataclass(frozen=True, slots=True)
class PlayerEntry:
    objective: str
    display_name: str
    category: str
    score: int
    rank: int
    total: int
    weighted: bool


@dataclass(frozen=True, slots=True)
class PlayerProfile:
    player: str
    weight: float
    weight_rank: int | None
    total_entries: int
    entries: tuple[PlayerEntry, ...]


@dataclass(frozen=True, slots=True)
class Snapshot:
    generated_at: str
    objectives: tuple[SnapshotObjective, ...]
    weight_leaderboard: tuple[WeightEntry, ...]
    players: dict[str, PlayerProfile]
