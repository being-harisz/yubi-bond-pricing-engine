"""Day-count fractions for P1 bond conventions.

Each public operation accepts Python ``date`` values and returns dimensionless years.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from math import fsum

from bond_engine.errors import DateOrderError, UnsupportedConventionError, ValidationError

SUPPORTED_DAY_COUNTS = frozenset(
    {
        "ACT_360",
        "ACT_365F",
        "THIRTY_360_BOND_BASIS",
        "THIRTY_E_360",
        "ACT_ACT_ISDA",
        "ACT_ACT_ICMA",
    }
)


def _is_leap_year(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _thirty_360_numerator(dc: str, start: date, end: date) -> int:
    d1 = 30 if start.day == 31 else start.day
    d2 = end.day
    if dc == "THIRTY_360_BOND_BASIS":
        if d1 == 30:
            d2 = min(d2, 30)
    else:
        d1 = min(d1, 30)
        d2 = min(d2, 30)
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + d2 - d1


def day_count_days(dc: str, start: date, end: date) -> int:
    """Return actual elapsed days for actual conventions, and 30/360 numerator days otherwise."""
    if dc not in SUPPORTED_DAY_COUNTS:
        raise UnsupportedConventionError("day_count", dc)
    if end < start:
        raise DateOrderError("date_range")
    if dc in {"ACT_360", "ACT_365F", "ACT_ACT_ISDA", "ACT_ACT_ICMA"}:
        return (end - start).days
    return _thirty_360_numerator(dc, start, end)


def _act_act_isda(start: date, end: date) -> float:
    """Sum elapsed portions of every touched calendar year using 365/366 year lengths."""
    if end < start:
        raise DateOrderError("date_range")
    if start == end:
        return 0.0

    parts: list[float] = []
    cursor = start
    while cursor.year < end.year:
        next_january = date(cursor.year + 1, 1, 1)
        segment_end = min(next_january, end)
        denominator = 366 if _is_leap_year(cursor.year) else 365
        parts.append((segment_end - cursor).days / denominator)
        cursor = segment_end

    if cursor.year == end.year:
        denominator = 366 if _is_leap_year(end.year) else 365
        parts.append((end - cursor).days / denominator)
    return fsum(parts)


def _validate_icma_inputs(
    start: date,
    end: date,
    ref_periods: Sequence[tuple[date, date]] | Iterable[tuple[date, date]] | None,
    freq: int | None,
) -> tuple[int, list[tuple[date, date]]]:
    if isinstance(freq, bool) or not isinstance(freq, int) or freq <= 0:
        raise ValidationError(
            "icma_frequency",
            "ACT_ACT_ICMA requires a positive integer coupon frequency",
        )
    if ref_periods is None:
        raise ValidationError("icma_reference_periods", "ACT_ACT_ICMA requires reference periods")

    periods: list[tuple[date, date]] = []
    for entry in ref_periods:
        if not isinstance(entry, tuple) or len(entry) != 2:
            raise ValidationError(
                "icma_reference_periods",
                "ACT_ACT_ICMA reference periods must be (start, end) date pairs",
            )
        period_start, period_end = entry
        if not isinstance(period_start, date) or not isinstance(period_end, date):
            raise ValidationError(
                "icma_reference_periods",
                "ACT_ACT_ICMA reference period bounds must be date instances",
            )
        if period_end < period_start:
            raise DateOrderError("icma_reference_period")
        if period_end == period_start:
            raise ValidationError(
                "icma_reference_periods",
                "ACT_ACT_ICMA reference periods must have positive duration",
            )
        if periods:
            prev_start, prev_end = periods[-1]
            if period_start < prev_start:
                raise DateOrderError(
                    "icma_reference_periods",
                    "ACT_ACT_ICMA reference periods must be chronologically ordered",
                )
            if period_start < prev_end:
                raise ValidationError(
                    "icma_reference_periods",
                    "ACT_ACT_ICMA reference periods must not overlap",
                )
            if period_start > prev_end:
                raise ValidationError(
                    "icma_reference_periods",
                    "ACT_ACT_ICMA reference periods must not contain gaps",
                )
        periods.append((period_start, period_end))

    if not periods:
        raise ValidationError("icma_reference_periods", "ACT_ACT_ICMA requires reference periods")
    if periods[0][0] > start or periods[-1][1] < end:
        raise ValidationError(
            "icma_reference_periods",
            "ACT_ACT_ICMA reference periods must completely cover the requested interval",
        )
    return freq, periods


def year_fraction(
    dc: str,
    start: date,
    end: date,
    *,
    ref_periods: Sequence[tuple[date, date]] | Iterable[tuple[date, date]] | None = None,
    freq: int | None = None,
) -> float:
    """Return a day-count fraction in years.

    ACT_ACT_ICMA requires explicit unadjusted ``ref_periods`` and positive ``freq``;
    for short stubs the caller supplies the notional regular reference period.
    """
    if dc not in SUPPORTED_DAY_COUNTS:
        raise UnsupportedConventionError("day_count", dc)
    if end < start:
        raise DateOrderError("date_range")

    validated_icma: tuple[int, list[tuple[date, date]]] | None = None
    if dc == "ACT_ACT_ICMA":
        validated_icma = _validate_icma_inputs(start, end, ref_periods, freq)

    if start == end:
        return 0.0

    if dc == "ACT_360":
        return (end - start).days / 360.0
    if dc == "ACT_365F":
        return (end - start).days / 365.0
    if dc in {"THIRTY_360_BOND_BASIS", "THIRTY_E_360"}:
        return _thirty_360_numerator(dc, start, end) / 360.0
    if dc == "ACT_ACT_ISDA":
        return _act_act_isda(start, end)

    assert validated_icma is not None
    valid_freq, periods = validated_icma
    parts: list[float] = []
    for period_start, period_end in periods:
        overlap_start = max(start, period_start)
        overlap_end = min(end, period_end)
        if overlap_start < overlap_end:
            period_days = (period_end - period_start).days
            overlap_days = (overlap_end - overlap_start).days
            parts.append(overlap_days / (valid_freq * period_days))
    return fsum(parts)
