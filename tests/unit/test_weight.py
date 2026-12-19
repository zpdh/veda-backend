from __future__ import annotations

import math

import pytest

from app.domain.weight import EntryRow, calculate_weight_for_rows


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ([EntryRow(1, 100, 30, 1)], 269.1950128015764),
        ([EntryRow(2, 80, 30, 1)], 212.60945735034065),
        (
            [EntryRow(1, 100, 30, 1), EntryRow(3, 40, 15, 4)],
            464.9597066194695,
        ),
        ([EntryRow(1, 500, 15, 4)], 1291.9988081494862),
        (
            [
                EntryRow(1, 100, 15, 4),
                EntryRow(2, 80, 5, 2),
                EntryRow(3, 50, 4, 4),
            ],
            463.32065118568653,
        ),
        ([EntryRow(4, 60, 8, 4)], 83.52723145236057),
        ([EntryRow(1, 0, 15, 4)], 0.0),
        ([], 0.0),
    ],
)
def test_golden_values(entries: list[EntryRow], expected: float) -> None:
    assert calculate_weight_for_rows(entries) == pytest.approx(
        expected, rel=1e-9, abs=1e-9
    )


def test_accepts_tuple_sequence() -> None:
    entries = (EntryRow(1, 500, 15, 4),)
    assert calculate_weight_for_rows(entries) == pytest.approx(
        1291.9988081494862, rel=1e-9, abs=1e-9
    )


def test_rank_boosts() -> None:
    base = calculate_weight_for_rows([EntryRow(4, 100, 15, 4)])
    rank_1 = calculate_weight_for_rows([EntryRow(1, 100, 15, 4)])
    rank_2 = calculate_weight_for_rows([EntryRow(2, 100, 15, 4)])
    rank_3 = calculate_weight_for_rows([EntryRow(3, 100, 15, 4)])

    assert rank_1 == pytest.approx(base * 1.06, rel=1e-9)
    assert rank_2 == pytest.approx(base * 1.04, rel=1e-9)
    assert rank_3 == pytest.approx(base * 1.02, rel=1e-9)


def test_group_size_scaling() -> None:
    weight_1 = calculate_weight_for_rows([EntryRow(4, 100, 15, 1)])
    weight_4 = calculate_weight_for_rows([EntryRow(4, 100, 15, 4)])
    weight_16 = calculate_weight_for_rows([EntryRow(4, 100, 15, 16)])

    assert weight_1 == pytest.approx(weight_4 * 0.5, rel=1e-9)
    assert weight_16 == pytest.approx(weight_4 * 2.0, rel=1e-9)


def test_effective_playtime_matches_segmented_curve() -> None:
    # Single entry, rank 4 (no boost), group 4 -> multiplier 15 * 0.7 = 10.5
    for value, minutes in [(1, 60), (60, 60), (500, 15)]:
        weight = calculate_weight_for_rows([EntryRow(4, value, minutes, 4)])
        hours = (value * minutes) / 60.0
        expected_effective = 0.75 * hours + 0.25 * 175 * (
            1.0 - math.exp(-hours / 175)
        )
        assert weight == pytest.approx(
            expected_effective * 15.0 * 0.7, rel=1e-9, abs=1e-9
        )


def test_large_playtime_asymptote() -> None:
    # Very large playtime approaches the linear slope 0.75 * hours + 43.75.
    value = 10_000
    minutes = 10_500  # 1,750,000 hours
    hours = (value * minutes) / 60.0
    weight = calculate_weight_for_rows([EntryRow(4, value, minutes, 4)])
    expected = (0.75 * hours + 0.25 * 175) * 15.0 * 0.7
    assert weight == pytest.approx(expected, rel=1e-6)


def test_diversification_single_board_is_seventy_percent() -> None:
    entries = [EntryRow(1, 100, 30, 1)]
    weight = calculate_weight_for_rows(entries)
    hours = (100 * 30) / 60.0
    effective = 0.75 * hours + 0.25 * 175 * (1.0 - math.exp(-hours / 175))
    raw = effective * 15.0 * math.sqrt(1 / 4) * 1.06
    assert weight == pytest.approx(raw * 0.7, rel=1e-9)


def test_diversification_two_equal_boards_no_penalty() -> None:
    entries = [
        EntryRow(1, 60, 60, 4),
        EntryRow(2, 60, 60, 4),
    ]
    hours = 60.0
    effective = 0.75 * hours + 0.25 * 175 * (1.0 - math.exp(-hours / 175))
    raw = effective * 15.0 * 1.06 + effective * 15.0 * 1.04
    assert calculate_weight_for_rows(entries) == pytest.approx(raw, rel=1e-9)


def test_diversification_unequal_boards_penalty() -> None:
    entries = [
        EntryRow(4, 50, 60, 4),  # 3000 minutes
        EntryRow(4, 20, 50, 4),  # 1000 minutes
    ]
    raw = 0.0
    for value, minutes in [(50, 60), (20, 50)]:
        hours = (value * minutes) / 60.0
        effective = 0.75 * hours + 0.25 * 175 * (1.0 - math.exp(-hours / 175))
        raw += effective * 15.0

    # shares 0.75 / 0.25 -> HHI 0.625 -> normalized 0.25 -> coeff 1 - 0.3*0.25
    assert calculate_weight_for_rows(entries) == pytest.approx(
        raw * 0.925, rel=1e-9
    )


def test_zero_total_playtime_does_not_divide_by_zero() -> None:
    entries = [EntryRow(1, 0, 15, 4), EntryRow(2, 0, 15, 4)]
    assert calculate_weight_for_rows(entries) == 0.0
