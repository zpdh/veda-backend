from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

DATA_VERSION_ID = "DataVersion"


@dataclass(frozen=True, slots=True)
class AdvancementDefinition:
    id: str
    limited_edition: bool = False


@dataclass(frozen=True, slots=True)
class AdvancementProgress:
    player: str
    completed: int
    total: int


def count_advancement_progress(
    player: str,
    definitions: Sequence[AdvancementDefinition]
    | Mapping[str, AdvancementDefinition],
    player_done: Mapping[str, bool],
) -> AdvancementProgress:
    definition_items = (
        definitions.values() if isinstance(definitions, Mapping) else definitions
    )

    eligible_ids: list[str] = []
    seen: set[str] = set()
    for definition in definition_items:
        if definition.id == DATA_VERSION_ID or definition.limited_edition:
            continue
        if definition.id in seen:
            continue
        seen.add(definition.id)
        eligible_ids.append(definition.id)

    completed = sum(1 for adv_id in eligible_ids if player_done.get(adv_id) is True)
    return AdvancementProgress(
        player=player,
        completed=completed,
        total=len(eligible_ids),
    )
