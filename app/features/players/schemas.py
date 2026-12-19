from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.domain.models import PlayerProfile


class PlayerSearchResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    players: list[str]


class PlayerEntrySchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    objective: str
    display_name: str = Field(alias="displayName")
    category: str
    score: int
    rank: int
    total: int
    weighted: bool


class PlayerProfileResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    player: str
    weight: float
    weight_rank: int | None = Field(alias="weightRank")
    total_entries: int = Field(alias="totalEntries")
    entries: list[PlayerEntrySchema]


def player_search_response(players: tuple[str, ...]) -> PlayerSearchResponse:
    return PlayerSearchResponse(players=list(players))


def player_profile_response(profile: PlayerProfile) -> PlayerProfileResponse:
    return PlayerProfileResponse(
        player=profile.player,
        weight=profile.weight,
        weightRank=profile.weight_rank,
        totalEntries=profile.total_entries,
        entries=[
            PlayerEntrySchema(
                objective=entry.objective,
                displayName=entry.display_name,
                category=entry.category,
                score=entry.score,
                rank=entry.rank,
                total=entry.total,
                weighted=entry.weighted,
            )
            for entry in profile.entries
        ],
    )
