from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

from app.domain.advancements import AdvancementDefinition
from app.domain.models import (
    LeaderboardPage,
    LeaderboardScore,
    ObjectiveInfo,
)


class ObjectiveWire(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    objective: str
    display_name: str = Field(alias="displayName")
    category: str


class ScoreWire(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    score: int
    rank: int


class LeaderboardPageWire(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    objective: str
    display_name: str = Field(alias="displayName")
    category: str
    page: int
    limit: int
    total: int
    scores: list[ScoreWire]


class AdvancementDefinitionWire(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    limited_edition: bool = False


class PlayerAdvancementWire(BaseModel):
    model_config = ConfigDict(extra="ignore")

    done: bool = False


def objective_wire_to_domain(wire: ObjectiveWire) -> ObjectiveInfo:
    return ObjectiveInfo(
        objective=wire.objective,
        display_name=wire.display_name,
        category=wire.category,
    )


def leaderboard_page_wire_to_domain(wire: LeaderboardPageWire) -> LeaderboardPage:
    return LeaderboardPage(
        objective=wire.objective,
        display_name=wire.display_name,
        category=wire.category,
        page=wire.page,
        limit=wire.limit,
        total=wire.total,
        scores=tuple(
            LeaderboardScore(name=score.name, score=score.score, rank=score.rank)
            for score in wire.scores
        ),
    )


def advancement_definitions_to_domain(
    definitions: Mapping[str, AdvancementDefinitionWire],
) -> tuple[AdvancementDefinition, ...]:
    return tuple(
        AdvancementDefinition(
            id=key,
            limited_edition=wire.limited_edition,
        )
        for key, wire in definitions.items()
    )


def player_advancements_to_domain(raw: Mapping[str, object]) -> dict[str, bool]:
    result: dict[str, bool] = {}
    for key, value in raw.items():
        if not isinstance(value, dict):
            continue
        wire = PlayerAdvancementWire.model_validate(value)
        result[key] = wire.done
    return result
