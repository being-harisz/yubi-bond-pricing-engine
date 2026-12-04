"""Schedule-based QuantLib ACT/ACT ICMA differential tests."""

import calendar
import random
from dataclasses import dataclass
from datetime import date, timedelta

import pytest
import QuantLib as ql

from bond_engine.conventions.day_count import year_fraction

SEED = 20260612
MISMATCH_TOLERANCE = 1e-12


@dataclass(frozen=True)
class IcmaCaseResult:
    """Single differential comparison outcome with category flags."""

    schedule_kind: str
    is_leap_case: bool
    is_multi_period: bool
    abs_error: float


def _qd(value: date) -> ql.Date:
    return ql.Date(value.day, value.month, value.year)


def _py_date(value: ql.Date) -> date:
    return date(value.year(), value.month(), value.dayOfMonth())


def _periods(py_dates: list[date]) -> list[tuple[date, date]]:
    return [(py_dates[i], py_dates[i + 1]) for i in range(len(py_dates) - 1)]


def _is_month_end(value: date) -> bool:
    return value.day == calendar.monthrange(value.year, value.month)[1]


def _add_months(value: date, months: int, *, anchor_day: int, eom: bool) -> date:
    total_months = (value.year * 12 + (value.month - 1)) + months
    year, zero_month = divmod(total_months, 12)
    month = zero_month + 1
    last_day = calendar.monthrange(year, month)[1]
    day = last_day if eom else min(anchor_day, last_day)
    return date(year, month, day)


def _schedule_dates(schedule: ql.Schedule) -> list[date]:
    return [_py_date(schedule[i]) for i in range(len(schedule))]


def _icma_ref_periods(
    schedule: ql.Schedule,
    freq: int,
    *,
    eom: bool,
) -> list[tuple[date, date]]:
    py_dates = _schedule_dates(schedule)
    months = 12 // freq
    num_periods = len(py_dates) - 1
    periods = _periods(py_dates)

    if not schedule.isRegular(1):
        boundary = py_dates[1]
        anchor_eom = eom and _is_month_end(boundary)
        notional_start = _add_months(
            boundary,
            -months,
            anchor_day=boundary.day,
            eom=anchor_eom,
        )
        assert notional_start < py_dates[0] < py_dates[1]
        periods[0] = (notional_start, py_dates[1])

    if num_periods > 1 and not schedule.isRegular(num_periods):
        boundary = py_dates[-2]
        anchor_eom = eom and _is_month_end(boundary)
        notional_end = _add_months(
            boundary,
            months,
            anchor_day=boundary.day,
            eom=anchor_eom,
        )
        assert py_dates[-2] < py_dates[-1] < notional_end
        periods[-1] = (py_dates[-2], notional_end)

    return periods


def _contains_leap_day(start: date, end: date) -> bool:
    for year in range(start.year, end.year + 1):
        if calendar.isleap(year):
            feb_29 = date(year, 2, 29)
            if start <= feb_29 <= end:
                return True
    return False


def _evaluate(
    schedule: ql.Schedule,
    schedule_kind: str,
    start: date,
    end: date,
    freq: int,
    *,
    eom: bool,
) -> IcmaCaseResult:
    ref_periods = _icma_ref_periods(schedule, freq, eom=eom)
    actual = year_fraction(
        "ACT_ACT_ICMA",
        start,
        end,
        ref_periods=ref_periods,
        freq=freq,
    )
    counter = ql.ActualActual(ql.ActualActual.ISMA, schedule)
    expected = counter.yearFraction(_qd(start), _qd(end))
    error = abs(actual - expected)

    overlapping = [(p, q) for p, q in ref_periods if max(start, p) < min(end, q)]
    is_leap_case = _contains_leap_day(start, end) or any(
        _contains_leap_day(p, q) for p, q in overlapping
    )
    is_multi_period = len(overlapping) > 1

    assert error <= MISMATCH_TOLERANCE, (
        f"ACT_ACT_ICMA mismatch ({schedule_kind}, freq={freq}, eom={eom}): "
        f"start={start} end={end} schedule={_schedule_dates(schedule)} "
        f"ref_periods={ref_periods} engine={actual:.17g} ql={expected:.17g} abs={error:.17g}"
    )

    return IcmaCaseResult(
        schedule_kind=schedule_kind,
        is_leap_case=is_leap_case,
        is_multi_period=is_multi_period,
        abs_error=error,
    )


def _report(category: str, results: list[IcmaCaseResult]) -> None:
    mismatches = sum(item.abs_error > MISMATCH_TOLERANCE for item in results)
    max_abs = max((item.abs_error for item in results), default=0.0)
    print(f"ICMA {category}: cases={len(results)} mismatches={mismatches} max_abs={max_abs:.17g}")
    assert mismatches == 0


def _pick_interval(
    rng: random.Random,
    py_dates: list[date],
    mode: str,
) -> tuple[date, date]:
    last_idx = len(py_dates) - 1
    if mode == "boundary_single":
        idx = rng.randint(0, last_idx - 1)
        return py_dates[idx], py_dates[idx + 1]
    if mode == "boundary_multi":
        start_idx = rng.randint(0, max(0, last_idx - 2))
        end_idx = rng.randint(min(last_idx, start_idx + 2), last_idx)
        return py_dates[start_idx], py_dates[end_idx]
    if mode == "interior_start":
        start_idx = rng.randint(0, last_idx - 1)
        p_start, p_end = py_dates[start_idx], py_dates[start_idx + 1]
        span = (p_end - p_start).days
        start = p_start + timedelta(days=rng.randint(1, max(1, span - 1)))
        end_idx = rng.randint(start_idx + 1, last_idx)
        return start, py_dates[end_idx]
    if mode == "interior_end":
        start_idx = rng.randint(0, max(0, last_idx - 1))
        end_idx = rng.randint(start_idx, last_idx - 1)
        p_start, p_end = py_dates[end_idx], py_dates[end_idx + 1]
        span = (p_end - p_start).days
        end = p_start + timedelta(days=rng.randint(1, max(1, span - 1)))
        start = py_dates[start_idx]
        if end <= start:
            end = p_end
        return start, end

    # interior_both: starts inside one period and ends inside same or later period
    start_idx = rng.randint(0, last_idx - 1)
    end_idx = rng.randint(start_idx, last_idx - 1)
    s_span = (py_dates[start_idx + 1] - py_dates[start_idx]).days
    e_span = (py_dates[end_idx + 1] - py_dates[end_idx]).days
    start = py_dates[start_idx] + timedelta(days=rng.randint(1, max(1, s_span - 1)))
    end = py_dates[end_idx] + timedelta(days=rng.randint(1, max(1, e_span - 1)))
    if end <= start:
        start, end = py_dates[start_idx], py_dates[end_idx + 1]
    return start, end


def _build_regular_schedule(
    dated: date,
    maturity: date,
    freq: int,
    *,
    eom: bool,
) -> ql.Schedule:
    schedule = ql.Schedule(
        _qd(dated),
        _qd(maturity),
        ql.Period(12 // freq, ql.Months),
        ql.WeekendsOnly(),
        ql.Unadjusted,
        ql.Unadjusted,
        ql.DateGeneration.Backward,
        eom,
    )
    py_dates = _schedule_dates(schedule)
    assert all(schedule.isRegular(idx) for idx in range(1, len(py_dates)))
    return schedule


def _build_short_first_stub_schedule(
    rng: random.Random,
    freq: int,
    *,
    eom: bool,
    maturity_year: int,
    maturity_month: int,
    maturity_day: int,
    tenors: int,
) -> ql.Schedule:
    months = 12 // freq
    maturity = date(maturity_year, maturity_month, maturity_day)
    anchor_eom = eom and _is_month_end(maturity)
    first_regular = _add_months(
        maturity,
        -tenors * months,
        anchor_day=maturity.day,
        eom=anchor_eom,
    )
    notional_prev = _add_months(
        maturity,
        -(tenors + 1) * months,
        anchor_day=maturity.day,
        eom=anchor_eom,
    )
    stub_span = (first_regular - notional_prev).days
    effective = notional_prev + timedelta(days=rng.randint(1, stub_span - 1))
    schedule = ql.Schedule(
        _qd(effective),
        _qd(maturity),
        ql.Period(months, ql.Months),
        ql.WeekendsOnly(),
        ql.Unadjusted,
        ql.Unadjusted,
        ql.DateGeneration.Backward,
        eom,
    )
    py_dates = _schedule_dates(schedule)
    assert not schedule.isRegular(1)
    assert all(schedule.isRegular(idx) for idx in range(2, len(py_dates)))
    return schedule


def _build_short_final_stub_schedule(
    rng: random.Random,
    freq: int,
    *,
    eom: bool,
    effective_year: int,
    effective_month: int,
    effective_day: int,
    tenors: int,
) -> ql.Schedule:
    months = 12 // freq
    effective = date(effective_year, effective_month, effective_day)
    anchor_eom = eom and _is_month_end(effective)
    penultimate_regular = _add_months(
        effective,
        tenors * months,
        anchor_day=effective.day,
        eom=anchor_eom,
    )
    notional_next = _add_months(
        penultimate_regular,
        months,
        anchor_day=penultimate_regular.day,
        eom=anchor_eom,
    )
    stub_span = (notional_next - penultimate_regular).days
    maturity = penultimate_regular + timedelta(days=rng.randint(1, stub_span - 1))
    schedule = ql.Schedule(
        _qd(effective),
        _qd(maturity),
        ql.Period(months, ql.Months),
        ql.WeekendsOnly(),
        ql.Unadjusted,
        ql.Unadjusted,
        ql.DateGeneration.Forward,
        eom,
    )
    py_dates = _schedule_dates(schedule)
    num_periods = len(py_dates) - 1
    assert num_periods >= 2
    assert not schedule.isRegular(num_periods)
    assert all(schedule.isRegular(idx) for idx in range(1, num_periods))
    return schedule


def test_schedule_based_minimal_compatibility() -> None:
    assert ql.__version__ == "1.44"
    incomplete = ql.Schedule([_qd(date(2024, 1, 1)), _qd(date(2024, 7, 1)), _qd(date(2025, 1, 1))])
    incomplete_counter = ql.ActualActual(ql.ActualActual.ISMA, incomplete)
    with pytest.raises(RuntimeError, match=r"full interface \(end of month\) not available"):
        incomplete_counter.yearFraction(_qd(date(2024, 2, 15)), _qd(date(2024, 8, 15)))

    schedule = _build_regular_schedule(date(2024, 1, 1), date(2025, 1, 1), 2, eom=False)
    counter = ql.ActualActual(ql.ActualActual.ISMA, schedule)
    start = date(2024, 2, 15)
    end = date(2024, 8, 15)
    expected = counter.yearFraction(_qd(start), _qd(end))
    actual = year_fraction(
        "ACT_ACT_ICMA",
        start,
        end,
        ref_periods=_icma_ref_periods(schedule, 2, eom=False),
        freq=2,
    )
    assert abs(actual - expected) <= MISMATCH_TOLERANCE


def test_act_act_icma_regular_schedules() -> None:
    rng = random.Random(SEED)
    results: list[IcmaCaseResult] = []
    modes = ("boundary_single", "boundary_multi", "interior_start", "interior_end", "interior_both")

    for i in range(320):
        freq = (1, 2, 4, 12)[i % 4]
        eom = bool(i % 2)
        month = (1, 2, 3, 6, 8, 12)[i % 6]
        start_year = 2000 + (i % 28)
        day = calendar.monthrange(start_year, month)[1] if eom else (1, 15, 28, 30)[i % 4]
        day = min(day, calendar.monthrange(start_year, month)[1])
        dated = date(start_year, month, day)
        tenors = 2 + (i % 5)
        maturity = _add_months(
            dated,
            tenors * (12 // freq),
            anchor_day=dated.day,
            eom=eom and _is_month_end(dated),
        )
        schedule = _build_regular_schedule(dated, maturity, freq, eom=eom)
        py_dates = _schedule_dates(schedule)
        start, end = _pick_interval(rng, py_dates, modes[i % len(modes)])
        results.append(_evaluate(schedule, "regular", start, end, freq, eom=eom))

    _report("regular schedules", results)


def test_act_act_icma_short_first_stub_schedules() -> None:
    rng = random.Random(SEED + 1)
    results: list[IcmaCaseResult] = []
    modes = ("boundary_single", "boundary_multi", "interior_start", "interior_end", "interior_both")

    for i in range(320):
        freq = (1, 2, 4, 12)[i % 4]
        eom = bool(i % 2)
        maturity_month = rng.choice((1, 2, 3, 6, 8, 12))
        maturity_year = 2024 + (i % 6)
        maturity_day = (
            calendar.monthrange(maturity_year, maturity_month)[1]
            if eom
            else rng.choice((1, 10, 15, 28))
        )
        schedule = _build_short_first_stub_schedule(
            rng,
            freq,
            eom=eom,
            maturity_year=maturity_year,
            maturity_month=maturity_month,
            maturity_day=maturity_day,
            tenors=rng.randint(2, 6),
        )
        py_dates = _schedule_dates(schedule)
        start, end = _pick_interval(rng, py_dates, modes[i % len(modes)])
        results.append(_evaluate(schedule, "short_first_stub", start, end, freq, eom=eom))

    _report("short first stubs", results)


def test_act_act_icma_short_final_stub_schedules() -> None:
    rng = random.Random(SEED + 2)
    results: list[IcmaCaseResult] = []
    modes = ("boundary_single", "boundary_multi", "interior_start", "interior_end", "interior_both")

    for i in range(320):
        freq = (1, 2, 4, 12)[i % 4]
        eom = bool(i % 2)
        effective_month = rng.choice((1, 2, 3, 6, 8, 12))
        effective_year = 2018 + (i % 6)
        effective_day = (
            calendar.monthrange(effective_year, effective_month)[1]
            if eom
            else rng.choice((1, 10, 15, 28))
        )
        schedule = _build_short_final_stub_schedule(
            rng,
            freq,
            eom=eom,
            effective_year=effective_year,
            effective_month=effective_month,
            effective_day=effective_day,
            tenors=rng.randint(2, 6),
        )
        py_dates = _schedule_dates(schedule)
        start, end = _pick_interval(rng, py_dates, modes[i % len(modes)])
        results.append(_evaluate(schedule, "short_final_stub", start, end, freq, eom=eom))

    _report("short final stubs", results)


def test_act_act_icma_edge_cases_and_category_statistics() -> None:
    """Verify leap-year, Feb-end, month-end, interior, and multi-period edge cases.

    Classification rules across the five reported categories (cases may belong to multiple):
    - regular schedules: all periods satisfy ``schedule.isRegular(i) == True``
    - short first stubs: first period satisfies ``schedule.isRegular(1) == False``
    - short final stubs: final period satisfies ``schedule.isRegular(N) == False``
    - leap-year cases: interval or an overlapping reference period contains Feb 29
    - multi-period intervals: interval overlaps at least two reference periods
    """
    rng = random.Random(SEED + 3)
    all_results: list[IcmaCaseResult] = []

    # 1. Explicit leap-year, Feb-end, and month-end edge cases across all 4 frequencies
    for freq in (1, 2, 4, 12):
        for eom in (False, True):
            reg_feb = _build_regular_schedule(
                date(2023, 2, 28),
                date(2026, 2, 28),
                freq,
                eom=eom,
            )
            all_results.append(
                _evaluate(reg_feb, "regular", date(2024, 2, 28), date(2024, 3, 31), freq, eom=eom)
            )
            all_results.append(
                _evaluate(reg_feb, "regular", date(2023, 12, 15), date(2025, 2, 28), freq, eom=eom)
            )

            reg_leap_anchor = _build_regular_schedule(
                date(2024, 2, 29),
                date(2028, 2, 29),
                freq,
                eom=eom,
            )
            py_leap = _schedule_dates(reg_leap_anchor)
            all_results.append(
                _evaluate(
                    reg_leap_anchor,
                    "regular",
                    py_leap[0],
                    py_leap[min(len(py_leap) - 1, 2)],
                    freq,
                    eom=eom,
                )
            )

            # Short first stub crossing 2024-02-29 with Feb/month-end maturity
            first_stub = _build_short_first_stub_schedule(
                rng,
                freq,
                eom=eom,
                maturity_year=2026,
                maturity_month=2,
                maturity_day=28,
                tenors=2 * freq,
            )
            py_first = _schedule_dates(first_stub)
            all_results.append(
                _evaluate(
                    first_stub,
                    "short_first_stub",
                    py_first[0],
                    py_first[min(len(py_first) - 1, 2)],
                    freq,
                    eom=eom,
                )
            )
            all_results.append(
                _evaluate(
                    first_stub,
                    "short_first_stub",
                    py_first[0],
                    py_first[-1],
                    freq,
                    eom=eom,
                )
            )

            # Short final stub crossing 2024-02-29 with month-end effective date
            final_stub = _build_short_final_stub_schedule(
                rng,
                freq,
                eom=eom,
                effective_year=2023,
                effective_month=8,
                effective_day=31,
                tenors=2 if freq == 1 else (3 if freq <= 4 else 8),
            )
            py_final = _schedule_dates(final_stub)
            all_results.append(
                _evaluate(
                    final_stub,
                    "short_final_stub",
                    date(2024, 2, 29),
                    py_final[-1],
                    freq,
                    eom=eom,
                )
            )

    # 2. Seeded corpus across all three schedule types and edge modes
    modes = ("boundary_single", "boundary_multi", "interior_start", "interior_end", "interior_both")
    for i in range(160):
        freq = (1, 2, 4, 12)[i % 4]
        eom = bool(i % 2)
        mode = modes[i % len(modes)]

        reg_maturity = date(
            2022 + (i % 5),
            (1, 2, 3, 6, 8, 12)[i % 6],
            28 if i % 6 == 1 else (31 if (i % 6) in (0, 2, 4, 5) else 30),
        )
        reg_dated = _add_months(
            reg_maturity,
            -(3 + i % 3) * (12 // freq),
            anchor_day=reg_maturity.day,
            eom=eom and _is_month_end(reg_maturity),
        )
        reg = _build_regular_schedule(reg_dated, reg_maturity, freq, eom=eom)
        s_reg, e_reg = _pick_interval(rng, _schedule_dates(reg), mode)
        all_results.append(_evaluate(reg, "regular", s_reg, e_reg, freq, eom=eom))

        sfs = _build_short_first_stub_schedule(
            rng,
            freq,
            eom=eom,
            maturity_year=2024 + (i % 5),
            maturity_month=(2, 3, 6, 12)[i % 4],
            maturity_day=(
                calendar.monthrange(2024 + (i % 5), (2, 3, 6, 12)[i % 4])[1]
                if eom
                else (15, 28)[i % 2]
            ),
            tenors=2 + (i % 4),
        )
        s_sfs, e_sfs = _pick_interval(rng, _schedule_dates(sfs), mode)
        all_results.append(_evaluate(sfs, "short_first_stub", s_sfs, e_sfs, freq, eom=eom))

        sfin = _build_short_final_stub_schedule(
            rng,
            freq,
            eom=eom,
            effective_year=2020 + (i % 5),
            effective_month=(2, 3, 8, 12)[i % 4],
            effective_day=(
                calendar.monthrange(2020 + (i % 5), (2, 3, 8, 12)[i % 4])[1]
                if eom
                else (1, 28)[i % 2]
            ),
            tenors=2 + (i % 4),
        )
        s_sfin, e_sfin = _pick_interval(rng, _schedule_dates(sfin), mode)
        all_results.append(_evaluate(sfin, "short_final_stub", s_sfin, e_sfin, freq, eom=eom))

    categories = (
        ("regular schedules", [r for r in all_results if r.schedule_kind == "regular"]),
        ("short first stubs", [r for r in all_results if r.schedule_kind == "short_first_stub"]),
        ("short final stubs", [r for r in all_results if r.schedule_kind == "short_final_stub"]),
        ("leap-year cases", [r for r in all_results if r.is_leap_case]),
        ("multi-period intervals", [r for r in all_results if r.is_multi_period]),
    )
    for name, bucket in categories:
        assert bucket, f"Expected non-empty category: {name}"
        _report(name, bucket)
