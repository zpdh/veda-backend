from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from app.domain.advancements import AdvancementProgress


class AdvancementProgressResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    player: str
    completed: int
    total: int


def advancement_progress_response(
    progress: AdvancementProgress,
) -> AdvancementProgressResponse:
    return AdvancementProgressResponse(
        player=progress.player,
        completed=progress.completed,
        total=progress.total,
    )
