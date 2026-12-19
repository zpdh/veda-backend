from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.domain.models import (
    LeaderboardPage,
    ObjectiveSummary,
    WeightEntry,
)


class ObjectiveSummarySchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    objective: str
    display_name: str = Field(alias="displayName")
    category: str
    weighted: bool


class ObjectivesResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    objectives: list[ObjectiveSummarySchema]


class WeightEntrySchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    rank: int
    player: str
    weight: float


class WeightLeaderboardResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    generated_at: str = Field(alias="generatedAt")
    page: int
    limit: int
    total: int
    entries: list[WeightEntrySchema]


class LeaderboardScoreSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    name: str
    score: int
    rank: int


class LeaderboardPageResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    objective: str
    display_name: str = Field(alias="displayName")
    category: str
    page: int
    limit: int
    total: int
    scores: list[LeaderboardScoreSchema]


def objectives_response(
    objectives: tuple[ObjectiveSummary, ...],
) -> ObjectivesResponse:
    return ObjectivesResponse(
        objectives=[
            ObjectiveSummarySchema(
                objective=item.objective,
                displayName=item.display_name,
                category=item.category,
                weighted=item.weighted,
            )
            for item in objectives
        ]
    )


def weight_leaderboard_response(
    generated_at: str,
    page: int,
    limit: int,
    total: int,
    entries: tuple[WeightEntry, ...],
) -> WeightLeaderboardResponse:
    return WeightLeaderboardResponse(
        generatedAt=generated_at,
        page=page,
        limit=limit,
        total=total,
        entries=[
            WeightEntrySchema(
                rank=entry.rank,
                player=entry.player,
                weight=round(entry.weight, 2),
            )
            for entry in entries
        ],
    )


def leaderboard_page_response(page: LeaderboardPage) -> LeaderboardPageResponse:
    return LeaderboardPageResponse(
        objective=page.objective,
        displayName=page.display_name,
        category=page.category,
        page=page.page,
        limit=page.limit,
        total=page.total,
        scores=[
            LeaderboardScoreSchema(
                name=score.name,
                score=score.score,
                rank=score.rank,
            )
            for score in page.scores
        ],
    )
