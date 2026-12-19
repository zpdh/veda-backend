from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ObjectiveWeightConfig:
    objective: str
    estimated_time_per_completion_minutes: int
    group_size: int


@dataclass(frozen=True, slots=True)
class EntryRow:
    rank: int
    value: int
    estimated_time_per_completion_minutes: int
    group_size: int


@dataclass(frozen=True, slots=True)
class WeightConstants:
    weight_index: float = 15.0
    decay_floor: float = 0.75
    diversification_max_penalty: float = 0.3
    decay_threshold_hours: int = 175
    rank_boosts: tuple[tuple[int, float], ...] = ((1, 0.06), (2, 0.04), (3, 0.02))

    def rank_boost(self, rank: int) -> float:
        for boosted_rank, boost in self.rank_boosts:
            if boosted_rank == rank:
                return boost
        return 0.0


DEFAULT_WEIGHT_CONSTANTS = WeightConstants()


def calculate_weight_for_rows(
    entries: Sequence[EntryRow],
    constants: WeightConstants = DEFAULT_WEIGHT_CONSTANTS,
) -> float:
    if not entries:
        return 0.0

    playtimes = [e.value * e.estimated_time_per_completion_minutes for e in entries]
    total_playtime = sum(playtimes)

    raw_score = 0.0
    for entry, playtime in zip(entries, playtimes, strict=True):
        leaderboard_weight = constants.weight_index * math.sqrt(entry.group_size / 4)
        rank_factor = 1.0 + constants.rank_boost(entry.rank)
        raw_score += (
            _effective_playtime(playtime, constants)
            * leaderboard_weight
            * rank_factor
        )

    if raw_score == 0.0 or total_playtime == 0:
        return 0.0

    diversification = _diversification_coefficient(playtimes, constants)
    return raw_score * diversification


def _effective_playtime(playtime_minutes: int, constants: WeightConstants) -> float:
    hours = playtime_minutes / 60.0
    linear_comp = constants.decay_floor * hours
    exp_comp = (
        (1.0 - constants.decay_floor)
        * constants.decay_threshold_hours
        * (1.0 - math.exp(-hours / constants.decay_threshold_hours))
    )
    return linear_comp + exp_comp


def _diversification_coefficient(
    playtimes: Sequence[int],
    constants: WeightConstants,
) -> float:
    max_penalty = constants.diversification_max_penalty
    count = len(playtimes)
    if count <= 1:
        return 1.0 - max_penalty

    total = sum(playtimes)
    if total == 0:
        return 1.0 - max_penalty

    hhi = sum((playtime / total) ** 2 for playtime in playtimes)
    hhi_normalized = (hhi - 1.0 / count) / (1.0 - 1.0 / count)
    return 1.0 - max_penalty * hhi_normalized
