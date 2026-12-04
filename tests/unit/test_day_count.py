"""P1 unit tests for all day-count conventions."""

import calendar
from datetime import date

import pytest

from bond_engine.conventions.day_count import (
    SUPPORTED_DAY_COUNTS,
    day_count_days,
    year_fraction,
)
from bond_engine.errors import (
    BondEngineError,
    DateOrderError,
    UnsupportedConventionError,
    ValidationError,
)


def _add_months(value: date, months: int, *, anchor_day: int, eom: bool) -> date:
    total_months = (value.year * 12 + (value.month - 1)) + months
    year, zero_month = divmod(total_months, 12)
    month = zero_month + 1
    last_day = calendar.monthrange(year, month)[1]
    day = last_day if eom else min(anchor_day, last_day)
    return date(year, month, day)


def _derive_notional_ref_periods(
    coupon_dates: list[date],
    freq: int,
    *,
    stub_side: str = "none",
    eom: bool = False,
) -> list[tuple[date, date]]:
    months = 12 // freq
    periods = [(coupon_dates[i], coupon_dates[i + 1]) for i in range(len(coupon_dates) - 1)]
    if stub_side == "first":
        boundary = coupon_dates[1]
        is_eom = eom and boundary.day == calendar.monthrange(boundary.year, boundary.month)[1]
        notional_start = _add_months(boundary, -months, anchor_day=boundary.day, eom=is_eom)
        periods[0] = (notional_start, boundary)
    elif stub_side == "final":
        boundary = coupon_dates[-2]
        is_eom = eom and boundary.day == calendar.monthrange(boundary.year, boundary.month)[1]
        notional_end = _add_months(boundary, months, anchor_day=boundary.day, eom=is_eom)
        periods[-1] = (boundary, notional_end)
    return periods


def test_supported_conventions() -> None:
    assert SUPPORTED_DAY_COUNTS == frozenset(
        {
            "ACT_360",
            "ACT_365F",
            "THIRTY_360_BOND_BASIS",
            "THIRTY_E_360",
            "ACT_ACT_ISDA",
            "ACT_ACT_ICMA",
        }
    )


def test_same_date_and_invalid_order() -> None:
    for dc in SUPPORTED_DAY_COUNTS:
        if dc == "ACT_ACT_ICMA":
            assert (
                year_fraction(
                    dc,
                    date(2024, 1, 1),
                    date(2024, 1, 1),
                    ref_periods=[(date(2024, 1, 1), date(2024, 7, 1))],
                    freq=2,
                )
                == 0.0
            )
        else:
            assert year_fraction(dc, date(2024, 1, 1), date(2024, 1, 1)) == 0.0
    with pytest.raises(DateOrderError):
        year_fraction("ACT_360", date(2025, 1, 2), date(2025, 1, 1))


def test_unknown_convention_rejected_on_identical_dates() -> None:
    with pytest.raises(UnsupportedConventionError) as exc:
        year_fraction("NOT_A_DAY_COUNT", date(2024, 1, 1), date(2024, 1, 1))
    assert exc.value.code == "E_UNSUPPORTED_CONVENTION"


def test_actual_counts_and_unknown() -> None:
    assert year_fraction("ACT_360", date(2024, 1, 1), date(2024, 1, 31)) == 30 / 360
    assert year_fraction("ACT_365F", date(2024, 1, 1), date(2024, 1, 31)) == 30 / 365
    assert day_count_days("ACT_365F", date(2024, 1, 1), date(2024, 1, 31)) == 30
    with pytest.raises(UnsupportedConventionError):
        year_fraction("UNKNOWN", date(2024, 1, 1), date(2024, 1, 2))


def test_isda_leap_and_multi_year() -> None:
    assert year_fraction("ACT_ACT_ISDA", date(2024, 2, 28), date(2024, 2, 29)) == 1 / 366
    assert year_fraction("ACT_ACT_ISDA", date(2023, 12, 31), date(2024, 1, 2)) == pytest.approx(
        1 / 365 + 1 / 366
    )


def test_deterministic_month_end_and_same_date_cases() -> None:
    for start, end in (
        (date(2024, 1, 30), date(2024, 1, 30)),
        (date(2024, 1, 31), date(2024, 1, 31)),
        (date(2024, 2, 28), date(2024, 2, 28)),
        (date(2024, 2, 29), date(2024, 2, 29)),
    ):
        assert year_fraction("ACT_360", start, end) == 0.0
        assert year_fraction("THIRTY_360_BOND_BASIS", start, end) == 0.0
        assert year_fraction("THIRTY_E_360", start, end) == 0.0

    for start, end in (
        (date(2024, 1, 30), date(2024, 2, 28)),
        (date(2024, 1, 31), date(2024, 2, 29)),
        (date(2024, 2, 29), date(2024, 3, 31)),
    ):
        assert year_fraction("THIRTY_360_BOND_BASIS", start, end) >= 0.0
        assert year_fraction("THIRTY_E_360", start, end) >= 0.0


def test_icma_regular_and_short_first_stub() -> None:
    regular = _derive_notional_ref_periods(
        [date(2024, 1, 1), date(2025, 1, 1), date(2026, 1, 1)],
        freq=1,
    )
    assert year_fraction(
        "ACT_ACT_ICMA",
        date(2024, 1, 1),
        date(2025, 1, 1),
        ref_periods=regular,
        freq=1,
    ) == pytest.approx(1.0)

    short_first = _derive_notional_ref_periods(
        [date(2024, 9, 1), date(2025, 1, 1), date(2025, 7, 1)],
        freq=2,
        stub_side="first",
    )
    assert short_first[0] == (date(2024, 7, 1), date(2025, 1, 1))
    assert year_fraction(
        "ACT_ACT_ICMA",
        date(2024, 9, 1),
        date(2025, 1, 1),
        ref_periods=short_first,
        freq=2,
    ) == pytest.approx(122 / (2 * 184))


def test_icma_short_final_and_multi_period_notional_reference_periods() -> None:
    short_final = _derive_notional_ref_periods(
        [date(2024, 1, 1), date(2024, 7, 1), date(2025, 1, 1), date(2025, 4, 1)],
        freq=2,
        stub_side="final",
    )
    assert short_final[-1] == (date(2025, 1, 1), date(2025, 7, 1))
    assert year_fraction(
        "ACT_ACT_ICMA",
        date(2025, 1, 1),
        date(2025, 4, 1),
        ref_periods=short_final,
        freq=2,
    ) == pytest.approx(90 / (2 * 181))

    short_first_span = _derive_notional_ref_periods(
        [date(2024, 3, 1), date(2024, 7, 1), date(2025, 1, 1)],
        freq=2,
        stub_side="first",
    )
    assert short_first_span[0] == (date(2024, 1, 1), date(2024, 7, 1))
    assert year_fraction(
        "ACT_ACT_ICMA",
        date(2024, 3, 1),
        date(2025, 1, 1),
        ref_periods=short_first_span,
        freq=2,
    ) == pytest.approx(122 / (2 * 182) + 184 / (2 * 184))


def test_icma_requires_explicit_parameters() -> None:
    with pytest.raises(ValidationError):
        year_fraction("ACT_ACT_ICMA", date(2024, 1, 1), date(2024, 7, 1))
    with pytest.raises(ValidationError):
        year_fraction(
            "ACT_ACT_ICMA",
            date(2024, 1, 1),
            date(2024, 7, 1),
            ref_periods=[(date(2024, 1, 1), date(2024, 7, 1))],
        )


def test_icma_validates_structure_on_equal_dates() -> None:
    with pytest.raises(ValidationError):
        year_fraction("ACT_ACT_ICMA", date(2024, 1, 1), date(2024, 1, 1))
    with pytest.raises(ValidationError):
        year_fraction(
            "ACT_ACT_ICMA",
            date(2024, 1, 1),
            date(2024, 1, 1),
            ref_periods=[(date(2024, 1, 1), date(2024, 7, 1))],
            freq=True,
        )
    with pytest.raises(ValidationError):
        year_fraction(
            "ACT_ACT_ICMA",
            date(2024, 1, 1),
            date(2024, 1, 1),
            ref_periods=[],
            freq=2,
        )
    with pytest.raises(ValidationError):
        year_fraction(
            "ACT_ACT_ICMA",
            date(2023, 12, 31),
            date(2023, 12, 31),
            ref_periods=[(date(2024, 1, 1), date(2024, 7, 1))],
            freq=2,
        )


@pytest.mark.parametrize(
    "bad_periods",
    [
        [(date(2024, 1, 1), date(2024, 1, 1)), (date(2024, 1, 1), date(2024, 7, 1))],
        [(date(2024, 7, 1), date(2024, 1, 1)), (date(2024, 7, 1), date(2025, 1, 1))],
        [(date(2024, 7, 1), date(2025, 1, 1)), (date(2024, 1, 1), date(2024, 7, 1))],
        [(date(2024, 1, 1), date(2024, 7, 2)), (date(2024, 7, 1), date(2025, 1, 1))],
        [(date(2024, 1, 1), date(2024, 6, 30)), (date(2024, 7, 1), date(2025, 1, 1))],
        [(date(2024, 2, 1), date(2024, 7, 1)), (date(2024, 7, 1), date(2025, 1, 1))],
        [(date(2024, 1, 1), date(2024, 7, 1))],
    ],
)
def test_icma_rejects_invalid_reference_periods(bad_periods: list[tuple[date, date]]) -> None:
    with pytest.raises(BondEngineError):
        year_fraction(
            "ACT_ACT_ICMA",
            date(2024, 1, 15),
            date(2024, 10, 15),
            ref_periods=bad_periods,
            freq=2,
        )
