"""Deterministic QuantLib differential tests for P1 conventions."""

import random
from datetime import date, timedelta
from math import fsum

import QuantLib as ql

from bond_engine.conventions.business_days import add_business_days, adjust
from bond_engine.conventions.calendars import WEEKENDS_ONLY
from bond_engine.conventions.day_count import year_fraction

SEED = 20260612
CASES = 10_000


def _ql_date(value: date) -> ql.Date:
    return ql.Date(value.day, value.month, value.year)


def _py_date(value: ql.Date) -> date:
    return date(value.year(), value.month(), value.dayOfMonth())


def _random_dates(rng: random.Random) -> tuple[date, date]:
    start = date(1950, 1, 1) + timedelta(days=rng.randint(0, 27_000))
    end = start + timedelta(days=rng.randint(0, 365 * 40))
    return start, end


def _compare(dc_name: str, counter: object, generator: object) -> tuple[float, float, int]:
    rng = random.Random(SEED)
    errors: list[float] = []
    mismatches = 0
    for _ in range(CASES):
        start, end = generator(rng)
        actual = year_fraction(dc_name, start, end)
        expected = counter.yearFraction(_ql_date(start), _ql_date(end))
        error = abs(actual - expected)
        errors.append(error)
        if error > 1e-12:
            mismatches += 1
            if mismatches <= 3:
                print(
                    f"{dc_name} mismatch: {start} {end} "
                    f"engine={actual:.17g} ql={expected:.17g} abs={error:.17g}"
                )

    return max(errors), fsum(errors) / len(errors), mismatches


def test_quantlib_day_count_differential() -> None:
    assert ql.__version__ == "1.44"
    counters = (
        ("ACT_360", ql.Actual360()),
        ("ACT_365F", ql.Actual365Fixed()),
        ("THIRTY_360_BOND_BASIS", ql.Thirty360(ql.Thirty360.BondBasis)),
        ("THIRTY_E_360", ql.Thirty360(ql.Thirty360.European)),
        ("ACT_ACT_ISDA", ql.ActualActual(ql.ActualActual.ISDA)),
    )
    for dc_name, counter in counters:
        maximum, mean, mismatches = _compare(dc_name, counter, _random_dates)
        print(
            f"{dc_name}: cases={CASES} max_abs={maximum:.17g} "
            f"mean_abs={mean:.17g} mismatches={mismatches}"
        )
        assert mismatches == 0


def test_quantlib_business_day_adjustment_differential() -> None:
    assert ql.__version__ == "1.44"
    rng = random.Random(SEED + 10)

    # 1. Targeted weekends, consecutive holidays, month ends, and month-crossing cases
    holidays = {
        date(2024, 1, 1),
        date(2024, 1, 2),
        date(2024, 1, 31),
        date(2024, 2, 1),
        date(2024, 2, 29),
        date(2024, 3, 1),
        date(2024, 3, 29),
        date(2024, 5, 31),
        date(2024, 6, 28),
        date(2024, 7, 31),
        date(2024, 8, 1),
        date(2024, 8, 2),
        date(2024, 12, 30),
        date(2024, 12, 31),
        date(2025, 1, 1),
    }
    # Add seeded consecutive and isolated holidays across 2023-2026
    for _ in range(120):
        base = date(2023, 1, 1) + timedelta(days=rng.randint(0, 365 * 4))
        holidays.add(base)
        if rng.random() < 0.35:
            holidays.add(base + timedelta(days=1))

    bespoke = ql.BespokeCalendar("P1_BDC_DIFF")
    bespoke.addWeekend(ql.Saturday)
    bespoke.addWeekend(ql.Sunday)
    for holiday in sorted(holidays):
        bespoke.addHoliday(_ql_date(holiday))

    class QuantLibWrapperCalendar:
        def is_business_day(self, value: date) -> bool:
            return bespoke.isBusinessDay(_ql_date(value))

    wrapper = QuantLibWrapperCalendar()
    ql_weekends = ql.WeekendsOnly()

    test_dates = [
        date(2024, 1, 1),
        date(2024, 1, 6),
        date(2024, 1, 7),
        date(2024, 1, 31),
        date(2024, 2, 29),
        date(2024, 3, 29),
        date(2024, 3, 30),
        date(2024, 3, 31),
        date(2024, 5, 31),
        date(2024, 6, 29),
        date(2024, 6, 30),
        date(2024, 7, 31),
        date(2024, 8, 31),
        date(2024, 11, 30),
        date(2024, 12, 30),
        date(2024, 12, 31),
    ]
    test_dates.extend(
        date(2023, 1, 10) + timedelta(days=rng.randint(0, 365 * 3 + 300)) for _ in range(1_000)
    )

    bdc_map = (
        ("FOLLOWING", ql.Following),
        ("PRECEDING", ql.Preceding),
        ("MODIFIED_FOLLOWING", ql.ModifiedFollowing),
    )
    mismatches = 0
    for check_date in test_dates:
        ql_d = _ql_date(check_date)
        for bdc_name, ql_bdc in bdc_map:
            if adjust(check_date, bdc_name, WEEKENDS_ONLY) != _py_date(
                ql_weekends.adjust(ql_d, ql_bdc)
            ):
                mismatches += 1
            if adjust(check_date, bdc_name, wrapper) != _py_date(bespoke.adjust(ql_d, ql_bdc)):
                mismatches += 1

    # Also verify non-zero add_business_days offsets against QuantLib Calendar.advance
    for check_date in test_dates[:200]:
        ql_d = _ql_date(check_date)
        for offset in (-5, -1, 1, 5):
            if add_business_days(check_date, offset, wrapper) != _py_date(
                bespoke.advance(ql_d, offset, ql.Days)
            ):
                mismatches += 1

    assert mismatches == 0
