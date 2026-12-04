"""Pure coupon-schedule generation for P2 fixed-rate and zero-coupon bonds."""

from __future__ import annotations

import calendar
import hashlib
import math
from datetime import date
from functools import lru_cache

from bond_engine.conventions.business_days import adjust
from bond_engine.conventions.calendars import Calendar, load_calendar
from bond_engine.conventions.day_count import SUPPORTED_DAY_COUNTS
from bond_engine.errors import (
    DateOrderError,
    ScheduleError,
    UnsupportedConventionError,
    ValidationError,
)
from bond_engine.models import (
    CouponSchedule,
    CouponScheduleSpec,
    DateGeneration,
    SchedulePeriod,
    StubType,
)


def is_month_end(value: date) -> bool:
    """Return True when ``value`` is the final calendar day of its month."""
    return value.day == calendar.monthrange(value.year, value.month)[1]


def add_months(value: date, months: int, *, anchor_day: int, eom: bool) -> date:
    """Add calendar months from an explicit anchor, without iterative drift."""
    total_months = value.year * 12 + (value.month - 1) + months
    year, zero_month = divmod(total_months, 12)
    month = zero_month + 1
    last_day = calendar.monthrange(year, month)[1]
    day = last_day if eom else min(anchor_day, last_day)
    return date(year, month, day)


def calendar_fingerprint(calendar_value: Calendar) -> str:
    """Return a deterministic fingerprint for cache isolation across calendars."""
    calendar_id = getattr(calendar_value, "calendar_id", "WEEKENDS_ONLY")
    start = getattr(calendar_value, "start_date", None)
    end = getattr(calendar_value, "end_date", None)
    holidays = sorted(getattr(calendar_value, "_holidays", frozenset()))
    payload = repr((calendar_id, start, end, tuple(holidays))).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _validate_spec(spec: CouponScheduleSpec) -> None:
    if spec.maturity_date <= spec.dated_date:
        raise DateOrderError("maturity_date", "maturity date must be after dated date")
    if not math.isfinite(spec.face_value) or spec.face_value <= 0:
        raise ValidationError("face_value", "face value must be finite and greater than zero")
    if not math.isfinite(spec.coupon_rate) or spec.coupon_rate < 0:
        raise ValidationError("coupon_rate", "coupon rate must be finite and non-negative")
    if not math.isfinite(spec.redemption_per100) or spec.redemption_per100 <= 0:
        raise ValidationError(
            "redemption_per100", "redemption per 100 must be finite and greater than zero"
        )
    if spec.coupon_rate == 0:
        if spec.coupon_frequency is not None:
            raise ValidationError(
                "coupon_frequency", "zero-coupon bonds must have no coupon frequency"
            )
    elif spec.coupon_frequency not in (1, 2, 4, 12):
        raise ValidationError("coupon_frequency", "coupon frequency must be one of 1, 2, 4, 12")

    if spec.day_count not in SUPPORTED_DAY_COUNTS:
        raise UnsupportedConventionError("day_count", spec.day_count)

    if spec.first_coupon_date is not None:
        if spec.first_coupon_date <= spec.dated_date:
            raise ValidationError("first_coupon_date", "first coupon must be after dated date")
        if spec.first_coupon_date > spec.maturity_date:
            raise ValidationError("first_coupon_date", "first coupon cannot be after maturity")

    if spec.next_to_last_coupon_date is not None:
        if spec.next_to_last_coupon_date <= spec.dated_date:
            raise ValidationError(
                "next_to_last_coupon_date", "next-to-last coupon must be after dated date"
            )
        if spec.next_to_last_coupon_date >= spec.maturity_date:
            raise ValidationError(
                "next_to_last_coupon_date", "next-to-last coupon must be before maturity"
            )

    if (
        spec.first_coupon_date is not None
        and spec.next_to_last_coupon_date is not None
        and spec.first_coupon_date > spec.next_to_last_coupon_date
    ):
        raise ValidationError("coupon_dates", "first coupon cannot be after next-to-last coupon")


def _forward_boundaries(spec: CouponScheduleSpec) -> list[date]:
    """Generate strict coupon boundaries forward from dated or first-coupon anchor."""
    anchor = spec.first_coupon_date or spec.dated_date
    anchor_eom = spec.eom and is_month_end(anchor)
    months = 12 // int(spec.coupon_frequency)
    boundaries = [spec.dated_date]

    if spec.first_coupon_date is not None:
        boundaries.append(spec.first_coupon_date)

    k = 1
    while True:
        boundary = add_months(anchor, k * months, anchor_day=anchor.day, eom=anchor_eom)
        if boundary >= spec.maturity_date:
            if (
                spec.next_to_last_coupon_date is not None
                and spec.next_to_last_coupon_date not in boundaries
            ):
                boundaries.append(spec.next_to_last_coupon_date)
            break

        if spec.next_to_last_coupon_date is not None:
            if boundary > spec.next_to_last_coupon_date:
                if spec.next_to_last_coupon_date not in boundaries:
                    boundaries.append(spec.next_to_last_coupon_date)
                break
            if boundary == spec.next_to_last_coupon_date:
                boundaries.append(boundary)
                break

        if boundary > spec.dated_date and boundary not in boundaries:
            boundaries.append(boundary)
        k += 1

    boundaries.append(spec.maturity_date)
    unique = sorted(set(boundaries))
    if unique[0] != spec.dated_date or unique[-1] != spec.maturity_date:
        raise ScheduleError(
            "boundaries", "generated forward boundaries do not span dated to maturity"
        )
    if any(right <= left for left, right in zip(unique, unique[1:], strict=False)):
        raise ScheduleError("boundaries", "forward coupon boundaries are not strictly increasing")
    return unique


def _backward_boundaries(spec: CouponScheduleSpec) -> list[date]:
    """Generate strict coupon boundaries backward from maturity or next-to-last anchor."""
    months = 12 // int(spec.coupon_frequency)
    anchor = spec.next_to_last_coupon_date or spec.maturity_date
    anchor_eom = spec.eom and is_month_end(anchor)

    backwards: list[date] = []
    k = 1
    while True:
        boundary = add_months(anchor, -k * months, anchor_day=anchor.day, eom=anchor_eom)
        if boundary <= spec.dated_date:
            break
        backwards.append(boundary)
        k += 1

    boundaries = [spec.dated_date]
    if spec.next_to_last_coupon_date is not None:
        boundaries.append(spec.next_to_last_coupon_date)

    boundaries.extend(reversed(backwards))

    if spec.first_coupon_date is not None:
        boundaries.append(spec.first_coupon_date)

    boundaries.append(spec.maturity_date)
    unique = sorted(set(boundaries))

    for boundary in unique:
        if not spec.dated_date < boundary < spec.maturity_date:
            if boundary not in (spec.dated_date, spec.maturity_date):
                raise ScheduleError(
                    "boundaries", "invalid coupon boundary outside contractual range"
                )

    if unique[0] != spec.dated_date or unique[-1] != spec.maturity_date:
        raise ScheduleError(
            "boundaries", "generated backward boundaries do not span dated to maturity"
        )
    if any(right <= left for left, right in zip(unique, unique[1:], strict=False)):
        raise ScheduleError("boundaries", "backward coupon boundaries are not strictly increasing")
    return unique


def _reference_periods(
    spec: CouponScheduleSpec,
    boundaries: list[date],
) -> list[tuple[date, date]]:
    """Derive regular and stub reference periods for P1 ACT_ACT_ICMA."""
    months = 12 // int(spec.coupon_frequency)
    periods: list[tuple[date, date]] = []

    for index in range(len(boundaries) - 1):
        start = boundaries[index]
        end = boundaries[index + 1]
        if index == 0 and (
            spec.date_generation == DateGeneration.BACKWARD or spec.first_coupon_date is not None
        ):
            if spec.first_coupon_date is not None and end == spec.first_coupon_date:
                eom = spec.eom and is_month_end(end)
                ref_start = add_months(end, -months, anchor_day=end.day, eom=eom)
                periods.append((ref_start, end))
                continue

            regular_start = add_months(
                end,
                -months,
                anchor_day=spec.maturity_date.day
                if spec.date_generation == DateGeneration.BACKWARD
                and spec.next_to_last_coupon_date is None
                and end == spec.maturity_date
                else end.day,
                eom=spec.eom and is_month_end(end),
            )
            if start != regular_start:
                eom = spec.eom and is_month_end(end)
                ref_start = add_months(end, -months, anchor_day=end.day, eom=eom)
                if ref_start > start:
                    ref_start = start
                periods.append((ref_start, end))
                continue

        if index == len(boundaries) - 2 and (
            spec.date_generation == DateGeneration.FORWARD
            or spec.next_to_last_coupon_date is not None
        ):
            if spec.next_to_last_coupon_date is not None and start == spec.next_to_last_coupon_date:
                eom = spec.eom and is_month_end(start)
                ref_end = add_months(start, months, anchor_day=start.day, eom=eom)
                periods.append((start, ref_end))
                continue

            forward_anchor = spec.first_coupon_date or spec.dated_date
            anchor_day = (
                forward_anchor.day
                if spec.date_generation == DateGeneration.FORWARD
                and spec.next_to_last_coupon_date is None
                else start.day
            )
            anchor_eom = (
                spec.eom and is_month_end(forward_anchor)
                if spec.date_generation == DateGeneration.FORWARD
                and spec.next_to_last_coupon_date is None
                else spec.eom and is_month_end(start)
            )
            regular_end = add_months(
                start,
                months,
                anchor_day=anchor_day,
                eom=anchor_eom,
            )
            if end != regular_end:
                periods.append((start, regular_end))
                continue

        periods.append((start, end))
    return periods


@lru_cache(maxsize=256)
def generate_coupon_schedule_cached(
    dated_date: date,
    maturity_date: date,
    coupon_frequency: int | None,
    coupon_rate: float,
    face_value: float,
    redemption_per100: float,
    day_count: str,
    business_day_convention: str,
    calendar_id: str,
    eom: bool,
    date_generation: DateGeneration,
    first_coupon_date: date | None,
    next_to_last_coupon_date: date | None,
    calendar_fingerprint: str,
) -> CouponSchedule:
    """Cached pure schedule entry point with all schedule-affecting inputs in the key."""
    spec = CouponScheduleSpec(
        bond_id="CACHE_ENTRY",
        dated_date=dated_date,
        maturity_date=maturity_date,
        coupon_frequency=coupon_frequency,
        coupon_rate=coupon_rate,
        face_value=face_value,
        redemption_per100=redemption_per100,
        day_count=day_count,
        business_day_convention=business_day_convention,
        calendar_id=calendar_id,
        eom=eom,
        date_generation=date_generation,
        first_coupon_date=first_coupon_date,
        next_to_last_coupon_date=next_to_last_coupon_date,
    )
    return generate_coupon_schedule(spec)


def generate_coupon_schedule(spec: CouponScheduleSpec) -> CouponSchedule:
    """Generate a pure, immutable coupon schedule before settlement filtering."""
    _validate_spec(spec)

    if spec.coupon_rate == 0:
        calendar_value = load_calendar(spec.calendar_id)
        payment = adjust(spec.maturity_date, spec.business_day_convention, calendar_value)
        period = SchedulePeriod(
            period_number=1,
            accrual_start=spec.dated_date,
            accrual_end=spec.maturity_date,
            payment_date_unadjusted=spec.maturity_date,
            payment_date=payment,
            reference_start=spec.dated_date,
            reference_end=spec.maturity_date,
            regular=False,
            stub_type=StubType.NONE,
        )
        return CouponSchedule(
            periods=(period,),
            dated_date=spec.dated_date,
            maturity_date=spec.maturity_date,
            coupon_frequency=None,
            regular_first_period=False,
            regular_final_period=False,
            date_generation=spec.date_generation,
            eom=spec.eom,
        )

    calendar_value = load_calendar(spec.calendar_id)
    boundaries = (
        _forward_boundaries(spec)
        if spec.date_generation == DateGeneration.FORWARD
        else _backward_boundaries(spec)
    )
    reference_periods = _reference_periods(spec, boundaries)

    periods: list[SchedulePeriod] = []
    for index, (start, end) in enumerate(zip(boundaries, boundaries[1:], strict=False)):
        ref_start, ref_end = reference_periods[index]
        stub_type = StubType.NONE
        regular = True

        months = 12 // int(spec.coupon_frequency)
        if index == 0 and (
            spec.date_generation == DateGeneration.BACKWARD or spec.first_coupon_date is not None
        ):
            regular_start = add_months(
                end,
                -months,
                anchor_day=spec.maturity_date.day
                if spec.date_generation == DateGeneration.BACKWARD
                and spec.next_to_last_coupon_date is None
                and end == spec.maturity_date
                else end.day,
                eom=spec.eom and is_month_end(end),
            )
            if spec.first_coupon_date is not None or start != regular_start:
                stub_type = StubType.SHORT_FIRST
                regular = False
        if index == len(boundaries) - 2 and (
            spec.date_generation == DateGeneration.FORWARD
            or spec.next_to_last_coupon_date is not None
        ):
            forward_anchor = spec.first_coupon_date or spec.dated_date
            anchor_day = (
                forward_anchor.day
                if spec.date_generation == DateGeneration.FORWARD
                and spec.next_to_last_coupon_date is None
                else start.day
            )
            anchor_eom = (
                spec.eom and is_month_end(forward_anchor)
                if spec.date_generation == DateGeneration.FORWARD
                and spec.next_to_last_coupon_date is None
                else spec.eom and is_month_end(start)
            )
            notional_end = add_months(
                start,
                months,
                anchor_day=anchor_day,
                eom=anchor_eom,
            )
            if spec.next_to_last_coupon_date is not None or end != notional_end:
                stub_type = StubType.SHORT_FINAL
                regular = False

        payment_unadjusted = end
        payment = adjust(payment_unadjusted, spec.business_day_convention, calendar_value)
        periods.append(
            SchedulePeriod(
                period_number=index + 1,
                accrual_start=start,
                accrual_end=end,
                payment_date_unadjusted=payment_unadjusted,
                payment_date=payment,
                reference_start=ref_start,
                reference_end=ref_end,
                regular=regular,
                stub_type=stub_type,
            )
        )

    return CouponSchedule(
        periods=tuple(periods),
        dated_date=spec.dated_date,
        maturity_date=spec.maturity_date,
        coupon_frequency=int(spec.coupon_frequency),
        regular_first_period=periods[0].regular,
        regular_final_period=periods[-1].regular,
        date_generation=spec.date_generation,
        eom=spec.eom,
    )
