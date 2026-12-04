"""Pinned QuantLib 1.44 reference construction and Mode A pricing."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import QuantLib as ql

from bond_engine.models import Compounding
from bond_engine.validation.generator import GeneratedBond


@dataclass(frozen=True)
class ScheduleReference:
    """Independent schedule dates and parity flags."""

    engine_unadjusted: tuple[date, ...]
    quantlib_unadjusted: tuple[date, ...]
    engine_adjusted: tuple[date, ...]
    quantlib_adjusted: tuple[date, ...]
    unadjusted_matches: bool
    adjusted_matches: bool
    matches: bool


@dataclass(frozen=True)
class PricingReference:
    """Independent clean, dirty and accrued results."""

    clean_per100: float
    dirty_per100: float
    accrued_per100: float


@dataclass(frozen=True)
class UnsupportedReference:
    """Explicitly unsupported convention mapping result."""

    reason: str


def _qdate(value: date) -> ql.Date:
    return ql.Date(value.day, value.month, value.year)


def _pdate(value: ql.Date) -> date:
    return date(value.year(), value.month(), value.dayOfMonth())


def _frequency(frequency: int) -> ql.Period:
    months = 12 // frequency
    return ql.Period(months, ql.Months)


def _ql_frequency(frequency: int) -> ql.Frequency:
    return {
        1: ql.Annual,
        2: ql.Semiannual,
        4: ql.Quarterly,
        12: ql.Monthly,
    }[frequency]


def _calendar(calendar_id: str) -> ql.Calendar:
    if calendar_id == "WEEKENDS_ONLY":
        return ql.WeekendsOnly()
    if calendar_id == "IN":
        calendar = ql.BespokeCalendar("IN_ILLUSTRATIVE")
        calendar.addWeekend(ql.Saturday)
        calendar.addWeekend(ql.Sunday)
        path = Path("data/calendars/IN.csv")
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                text = line.strip()
                if text and not text.startswith("#") and not text.startswith("date,"):
                    raw = text.split(",", maxsplit=1)[0]
                    try:
                        holiday = date.fromisoformat(raw)
                    except ValueError:
                        continue
                    calendar.addHoliday(_qdate(holiday))
        return calendar
    raise ValueError(f"Unsupported calendar: {calendar_id}")


def _bdc(name: str) -> int:
    return {
        "UNADJUSTED": ql.Unadjusted,
        "FOLLOWING": ql.Following,
        "MODIFIED_FOLLOWING": ql.ModifiedFollowing,
        "PRECEDING": ql.Preceding,
    }[name]


def _day_counter(name: str, schedule: ql.Schedule | None = None) -> object:
    if name == "ACT_360":
        return ql.Actual360()
    if name == "ACT_365F":
        return ql.Actual365Fixed()
    if name == "THIRTY_360_BOND_BASIS":
        return ql.Thirty360(ql.Thirty360.BondBasis)
    if name == "THIRTY_E_360":
        return ql.Thirty360(ql.Thirty360.European)
    if name == "ACT_ACT_ISDA":
        return ql.ActualActual(ql.ActualActual.ISDA)
    if name == "ACT_ACT_ICMA":
        if schedule is None:
            raise ValueError("ACT_ACT_ICMA requires a QuantLib schedule")
        return ql.ActualActual(ql.ActualActual.ISMA, schedule)
    raise ValueError(f"Unsupported day count: {name}")


def build_schedule(record: GeneratedBond) -> tuple[ql.Schedule, ql.Schedule]:
    """Build unadjusted and adjusted QuantLib schedules independently."""
    spec = record.spec
    calendar = _calendar(spec.calendar_id)
    effective = _qdate(spec.dated_date)
    maturity = _qdate(spec.maturity_date)
    tenor = _frequency(int(spec.coupon_frequency)) if spec.coupon_frequency else ql.Period(ql.Once)
    generation = (
        ql.DateGeneration.Forward
        if spec.date_generation.value == "FORWARD"
        else ql.DateGeneration.Backward
    )

    unadjusted = ql.Schedule(
        effective,
        maturity,
        tenor,
        calendar,
        ql.Unadjusted,
        ql.Unadjusted,
        generation,
        spec.eom,
    )
    adjusted = ql.Schedule(
        effective,
        maturity,
        tenor,
        calendar,
        _bdc(spec.business_day_convention),
        _bdc(spec.business_day_convention),
        generation,
        spec.eom,
    )
    return unadjusted, adjusted


def compare_schedule(record: GeneratedBond) -> ScheduleReference:
    """Compare P2 schedule boundaries and adjusted payment dates to QuantLib."""
    from bond_engine.schedule.generator import generate_coupon_schedule

    spec = record.spec
    schedule = generate_coupon_schedule(spec)
    unadjusted, adjusted = build_schedule(record)

    engine_unadjusted = tuple(
        [spec.dated_date, *(period.accrual_end for period in schedule.periods)]
    )
    engine_adjusted = tuple(period.payment_date for period in schedule.periods)
    quantlib_unadjusted = tuple(_pdate(unadjusted[i]) for i in range(len(unadjusted)))
    quantlib_adjusted = tuple(_pdate(adjusted[i]) for i in range(1, len(adjusted)))

    unadjusted_matches = engine_unadjusted == quantlib_unadjusted
    adjusted_matches = engine_adjusted == quantlib_adjusted
    return ScheduleReference(
        engine_unadjusted=engine_unadjusted,
        quantlib_unadjusted=quantlib_unadjusted,
        engine_adjusted=engine_adjusted,
        quantlib_adjusted=quantlib_adjusted,
        unadjusted_matches=unadjusted_matches,
        adjusted_matches=adjusted_matches,
        matches=unadjusted_matches and adjusted_matches,
    )


def reference_pricing(record: GeneratedBond) -> PricingReference | UnsupportedReference:
    """Price a P4 record using independent QuantLib fixed-rate or zero-coupon bonds."""
    spec = record.spec
    unadjusted, _ = build_schedule(record)

    try:
        ql.Settings.instance().evaluationDate = _qdate(record.settlement_date)
        ql.Settings.instance().includeReferenceDateEvents = False

        if spec.coupon_rate == 0:
            if record.discount_day_count == "ACT_ACT_ICMA":
                return UnsupportedReference(
                    "QuantLib ZeroCouponBond has no coupon schedule for ACT_ACT_ICMA discounting"
                )
            bond = ql.ZeroCouponBond(
                0,
                _calendar(spec.calendar_id),
                spec.redemption_per100,
                _qdate(spec.maturity_date),
                _bdc(spec.business_day_convention),
                100.0,
                _qdate(spec.dated_date),
            )
        else:
            accrual = _day_counter(spec.day_count, unadjusted)
            bond = ql.FixedRateBond(
                0,
                100.0,
                unadjusted,
                [spec.coupon_rate],
                accrual,
                _bdc(spec.business_day_convention),
                spec.redemption_per100,
                _qdate(spec.dated_date),
            )

        live_dates = sorted(
            {
                _pdate(cf.date())
                for cf in bond.cashflows()
                if _pdate(cf.date()) > record.settlement_date
            }
        )
        if not live_dates:
            return UnsupportedReference("Bond has matured at settlement (no live cash flows)")

        discount_counter = _day_counter(record.discount_day_count, unadjusted)
        if record.compounding == Compounding.PERIODIC:
            freq = record.compounding_frequency or spec.coupon_frequency
            if freq is None:
                return UnsupportedReference(
                    "Periodic pricing requires an explicit compounding frequency"
                )
            rate = ql.InterestRate(
                record.yield_value,
                discount_counter,
                ql.Compounded,
                _ql_frequency(freq),
            )
        elif record.compounding == Compounding.CONTINUOUS:
            rate = ql.InterestRate(record.yield_value, discount_counter, ql.Continuous, ql.Annual)
        elif record.compounding == Compounding.SIMPLE:
            if len(live_dates) > 1:
                return UnsupportedReference(
                    "SIMPLE multi-cashflow discounting uses chained period simple rates in "
                    "QuantLib instead of direct 1/(1 + y*t) from settlement"
                )
            rate = ql.InterestRate(record.yield_value, discount_counter, ql.Simple, ql.Annual)
        else:
            return UnsupportedReference(f"Unsupported compounding: {record.compounding}")

        clean = ql.BondFunctions.cleanPrice(bond, rate, _qdate(record.settlement_date))
        accrued = ql.BondFunctions.accruedAmount(bond, _qdate(record.settlement_date))
        dirty = clean + accrued

        return PricingReference(
            clean_per100=float(clean),
            dirty_per100=float(dirty),
            accrued_per100=float(accrued),
        )
    except (RuntimeError, TypeError, ValueError) as exc:
        return UnsupportedReference(f"QuantLib reference unavailable: {exc}")
