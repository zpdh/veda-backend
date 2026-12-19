from __future__ import annotations

from app.domain.advancements import (
    AdvancementDefinition,
    count_advancement_progress,
)


def test_counts_only_eligible_completed_definitions() -> None:
    definitions = [
        AdvancementDefinition("AdvA"),
        AdvancementDefinition("AdvB"),
        AdvancementDefinition("AdvLimited", limited_edition=True),
        AdvancementDefinition("DataVersion"),
    ]
    player_done = {
        "AdvA": True,
        "AdvB": False,
        "AdvLimited": True,
        "DataVersion": True,
        "AdvUnknown": True,
    }

    progress = count_advancement_progress("wucatgoty", definitions, player_done)

    assert progress.player == "wucatgoty"
    assert progress.completed == 1
    assert progress.total == 2


def test_total_comes_from_definitions_not_player_data() -> None:
    definitions = {
        "AdvA": AdvancementDefinition("AdvA"),
        "AdvB": AdvancementDefinition("AdvB"),
        "AdvC": AdvancementDefinition("AdvC"),
    }
    player_done = {"AdvA": True, "AdvUnknown": True}

    progress = count_advancement_progress("player", definitions, player_done)

    assert progress.completed == 1
    assert progress.total == 3


def test_definition_mapping_with_limited_and_data_version() -> None:
    definitions = {
        "DataVersion": AdvancementDefinition("DataVersion"),
        "AdvA": AdvancementDefinition("AdvA"),
        "AdvLimited": AdvancementDefinition("AdvLimited", limited_edition=True),
    }
    player_done = {
        "DataVersion": True,
        "AdvA": True,
        "AdvLimited": True,
        "AdvGhost": True,
    }

    progress = count_advancement_progress("player", definitions, player_done)

    assert progress.completed == 1
    assert progress.total == 1


def test_duplicate_ids_in_sequence_are_deduped() -> None:
    definitions = [
        AdvancementDefinition("AdvA"),
        AdvancementDefinition("AdvA"),
        AdvancementDefinition("AdvB"),
    ]

    progress = count_advancement_progress(
        "player", definitions, {"AdvA": True, "AdvB": True}
    )

    assert progress.completed == 2
    assert progress.total == 2


def test_empty_definitions() -> None:
    progress = count_advancement_progress("player", [], {"AdvA": True})
    assert progress.completed == 0
    assert progress.total == 0
