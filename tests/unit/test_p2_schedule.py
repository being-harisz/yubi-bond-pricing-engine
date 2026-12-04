"""P2 coupon schedule unit and invariant tests."""

import calendar
from datetime import date

import pytest

from bond_engine.errors import DateOrderError, ValidationError
from bond_engine.models import CouponScheduleSpec, DateGeneration
from bond_engine.schedule.generator import generate_coupon_schedule


def make_spec(**overrides):
    values = {
        "bond_id": "P2-1",
        "dated_date": date(2024, 1, 15),
        "maturity_date": date(2027, 1, 15),
        "coupon_frequency": 2,
        "coupon_rate": 0.08,
        "face_value": 1000.0,
        "redemption_per100": 100.0,
        "day_count": "ACT_ACT_ICMA",
        "business_day_convention": "UNADJUSTED",
        "calendar_id": "WEEKENDS_ONLY",
        "eom": False,
        "date_generation": DateGeneration.BACKWARD,
    }
    values.update(overrides)
    return CouponScheduleSpec(**values)


def test_regular_annual_semiannual_quarterly_and_monthly() -> None:
    annual = generate_coupon_schedule(make_spec(coupon_frequency=1))
    semiannual = generate_coupon_schedule(make_spec(coupon_frequency=2))
    assert annual.periods[-1].accrual_end == date(2027, 1, 15)
    assert len(semiannual.periods) == 6
    assert semiannual.periods[0].accrual_start == date(2024, 1, 15)

    quarterly = generate_coupon_schedule(
        make_spec(coupon_frequency=4, maturity_date=date(2025, 1, 15))
    )
    monthly = generate_coupon_schedule(
        make_spec(coupon_frequency=12, maturity_date=date(2025, 1, 15))
    )
    assert len(quarterly.periods) == 4
    assert len(monthly.periods) == 12


def test_forward_uses_dated_anchor_without_first_coupon() -> None:
    schedule = generate_coupon_schedule(
        make_spec(
            date_generation=DateGeneration.FORWARD,
            maturity_date=date(2025, 7, 31),
            dated_date=date(2024, 1, 31),
            eom=True,
        )
    )
    ends = [period.accrual_end for period in schedule.periods]
    assert ends == [date(2024, 7, 31), date(2025, 1, 31), date(2025, 7, 31)]


def test_forward_uses_first_coupon_as_regular_anchor() -> None:
    schedule = generate_coupon_schedule(
        make_spec(
            date_generation=DateGeneration.FORWARD,
            dated_date=date(2024, 3, 15),
            first_coupon_date=date(2024, 9, 30),
            maturity_date=date(2026, 3, 30),
            eom=False,
        )
    )
    ends = [period.accrual_end for period in schedule.periods]
    assert ends[0] == date(2024, 9, 30)
    assert ends[1:] == [date(2025, 3, 30), date(2025, 9, 30), date(2026, 3, 30)]


def test_explicit_next_to_last_backward_anchor() -> None:
    schedule = generate_coupon_schedule(
        make_spec(
            dated_date=date(2024, 1, 15),
            maturity_date=date(2027, 1, 15),
            next_to_last_coupon_date=date(2026, 10, 15),
        )
    )
    boundaries = [schedule.periods[0].accrual_start]
    boundaries.extend(period.accrual_end for period in schedule.periods)
    assert date(2026, 10, 15) in boundaries
    assert boundaries[-1] == date(2027, 1, 15)


def test_forward_explicit_next_to_last_is_inserted() -> None:
    schedule = generate_coupon_schedule(
        make_spec(
            date_generation=DateGeneration.FORWARD,
            dated_date=date(2024, 1, 15),
            first_coupon_date=date(2024, 7, 15),
            next_to_last_coupon_date=date(2026, 10, 15),
            maturity_date=date(2027, 1, 15),
        )
    )
    boundaries = [schedule.periods[0].accrual_start]
    boundaries.extend(period.accrual_end for period in schedule.periods)
    assert date(2026, 10, 15) in boundaries
    assert boundaries[-1] == date(2027, 1, 15)


def test_zero_coupon_has_exactly_one_maturity_row() -> None:
    schedule = generate_coupon_schedule(
        make_spec(coupon_rate=0.0, coupon_frequency=None, maturity_date=date(2027, 1, 15))
    )
    assert len(schedule.periods) == 1
    period = schedule.periods[0]
    assert period.accrual_start == date(2024, 1, 15)
    assert period.accrual_end == date(2027, 1, 15)


def test_invalid_coupon_dates_and_maturity() -> None:
    with pytest.raises(DateOrderError):
        generate_coupon_schedule(make_spec(maturity_date=date(2024, 1, 15)))
    with pytest.raises(ValidationError):
        generate_coupon_schedule(make_spec(first_coupon_date=date(2023, 12, 31)))
    with pytest.raises(ValidationError):
        generate_coupon_schedule(make_spec(next_to_last_coupon_date=date(2027, 2, 15)))
    with pytest.raises(ValidationError):
        generate_coupon_schedule(
            make_spec(
                first_coupon_date=date(2026, 10, 15), next_to_last_coupon_date=date(2026, 1, 15)
            )
        )


def test_eom_dates_do_not_accumulate_drift() -> None:
    schedule = generate_coupon_schedule(
        make_spec(
            dated_date=date(2024, 1, 31),
            maturity_date=date(2025, 1, 31),
            eom=True,
            date_generation=DateGeneration.BACKWARD,
        )
    )
    for period in schedule.periods:
        assert (
            period.accrual_end.day
            == calendar.monthrange(period.accrual_end.year, period.accrual_end.month)[1]
        )


def test_short_first_and_short_final_stub_classification() -> None:
    short_first = generate_coupon_schedule(
        make_spec(
            date_generation=DateGeneration.FORWARD,
            dated_date=date(2024, 3, 15),
            first_coupon_date=date(2024, 9, 30),
            maturity_date=date(2025, 9, 30),
        )
    )
    assert short_first.periods[0].stub_type.value == "SHORT_FIRST"

    short_final = generate_coupon_schedule(
        make_spec(
            date_generation=DateGeneration.FORWARD,
            dated_date=date(2024, 1, 15),
            first_coupon_date=date(2024, 7, 15),
            next_to_last_coupon_date=date(2026, 10, 15),
            maturity_date=date(2027, 1, 15),
        )
    )
    assert short_final.periods[-1].stub_type.value == "SHORT_FINAL"


def test_schedule_cache_reuses_keyed_immutable_schedule() -> None:
    from bond_engine.schedule.generator import generate_coupon_schedule_cached

    generate_coupon_schedule_cached.cache_clear()
    first = generate_coupon_schedule_cached(
        date(2024, 1, 15),
        date(2027, 1, 15),
        2,
        0.08,
        1000.0,
        100.0,
        "ACT_ACT_ICMA",
        "UNADJUSTED",
        "WEEKENDS_ONLY",
        False,
        DateGeneration.BACKWARD,
        None,
        None,
        "calendar-a",
    )
    second = generate_coupon_schedule_cached(
        date(2024, 1, 15),
        date(2027, 1, 15),
        2,
        0.08,
        1000.0,
        100.0,
        "ACT_ACT_ICMA",
        "UNADJUSTED",
        "WEEKENDS_ONLY",
        False,
        DateGeneration.BACKWARD,
        None,
        None,
        "calendar-a",
    )
    third = generate_coupon_schedule_cached(
        date(2024, 1, 15),
        date(2027, 1, 15),
        2,
        0.08,
        1000.0,
        100.0,
        "ACT_ACT_ICMA",
        "UNADJUSTED",
        "WEEKENDS_ONLY",
        False,
        DateGeneration.BACKWARD,
        None,
        None,
        "calendar-b",
    )
    assert first is second
    assert first is not third


def test_schedule_dates_are_strictly_increasing_and_principal_once() -> None:
    schedule = generate_coupon_schedule(make_spec())
    starts = [schedule.periods[0].accrual_start]
    starts.extend(period.accrual_end for period in schedule.periods)
    assert all(right > left for left, right in zip(starts, starts[1:], strict=False))
    assert schedule.periods[-1].accrual_end == schedule.maturity_date
