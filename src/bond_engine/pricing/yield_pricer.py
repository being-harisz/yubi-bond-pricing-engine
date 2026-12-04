"""P3 Mode A yield-based fixed-rate bond pricing."""

from __future__ import annotations

from datetime import date, timedelta
from math import fsum, isfinite

from bond_engine.conventions.day_count import SUPPORTED_DAY_COUNTS, year_fraction
from bond_engine.errors import DomainError, UnsupportedConventionError, ValidationError
from bond_engine.models import (
    Compounding,
    CouponCashFlowSchedule,
    CouponSchedule,
    CouponScheduleSpec,
    YieldCashFlowTrace,
    YieldPricingResult,
)
from bond_engine.pricing.accrued import split_cashflows
from bond_engine.pricing.compounding import discount_factor


def price_yield(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    yield_value: float,
    compounding: Compounding | str,
    frequency: int | None,
    discount_day_count: str,
    *,
    trace: bool = False,
) -> YieldPricingResult:
    """Price a P2 bond at a single yield using adjusted payment-date filtering.

    Returns per-100 and actual-currency dirty/clean/accrued values. This function does
    not solve yields, discount curves, risk measures or settlement filtering by accrual date.
    """
    if not isinstance(settlement_date, date):
        raise ValidationError("settlement_date", "settlement date must be a date")
    if settlement_date < spec.dated_date:
        raise ValidationError("settlement_date", "settlement cannot be before dated date")
    if settlement_date > spec.maturity_date:
        raise ValidationError("settlement_date", "settlement cannot be after maturity")
    if not isinstance(yield_value, (int, float)) or isinstance(yield_value, bool):
        raise ValidationError("yield", "yield must be a real number")
    yield_float = float(yield_value)
    if not isfinite(yield_float):
        raise DomainError("yield", "yield must be finite")

    try:
        convention = (
            compounding if isinstance(compounding, Compounding) else Compounding(compounding)
        )
    except ValueError as exc:
        raise UnsupportedConventionError("compounding", str(compounding)) from exc

    if discount_day_count not in SUPPORTED_DAY_COUNTS:
        raise UnsupportedConventionError("discount_day_count", discount_day_count)
    if convention == Compounding.PERIODIC:
        if (
            isinstance(frequency, bool)
            or not isinstance(frequency, int)
            or frequency is None
            or frequency <= 0
        ):
            raise ValidationError("frequency", "periodic compounding requires a positive frequency")

    live_pairs, accrued_per100 = split_cashflows(spec, schedule, cashflows, settlement_date)

    reference_periods = [(period.reference_start, period.reference_end) for period, _ in live_pairs]
    if discount_day_count == "ACT_ACT_ICMA" and reference_periods:
        reference_periods = [
            (period.reference_start, period.reference_end) for period in schedule.periods
        ]
        # Section 6.6: extend trailing ICMA reference periods with the same period's days
        # when a holiday/weekend shift moves payment_date beyond the unadjusted end.
        max_payment_date = max(period.payment_date for period, _ in live_pairs)
        last_start, last_end = reference_periods[-1]
        last_days = (last_end - last_start).days
        while reference_periods[-1][1] < max_payment_date:
            prev_end = reference_periods[-1][1]
            reference_periods.append((prev_end, prev_end + timedelta(days=last_days)))

    pv_values: list[float] = []
    traces: list[YieldCashFlowTrace] = []

    icma_freq = frequency if frequency is not None else spec.coupon_frequency
    for period, row in live_pairs:
        if spec.coupon_rate == 0 and discount_day_count == "ACT_ACT_ICMA":
            # A zero-coupon bond has no coupon period frequency.  For discount
            # purposes, use the actual elapsed years rather than applying ICMA's
            # one-period coupon-frequency fraction to the full dated-to-maturity span.
            time = year_fraction(
                "ACT_ACT_ISDA",
                settlement_date,
                period.payment_date,
            )
        else:
            time = year_fraction(
                discount_day_count,
                settlement_date,
                period.payment_date,
                ref_periods=reference_periods,
                freq=icma_freq,
            )
        df = discount_factor(convention, yield_float, time, frequency)
        pv = row.total_per100 * df
        pv_values.append(pv)

        if trace:
            traces.append(
                YieldCashFlowTrace(
                    period_number=period.period_number,
                    accrual_start=period.accrual_start,
                    accrual_end=period.accrual_end,
                    payment_date=period.payment_date,
                    coupon_per100=row.coupon_per100,
                    principal_per100=row.principal_per100,
                    total_per100=row.total_per100,
                    discount_time=time,
                    discount_factor=df,
                    present_value_per100=pv,
                )
            )

    dirty_per100 = fsum(pv_values)
    clean_per100 = dirty_per100 - accrued_per100

    if not isfinite(dirty_per100) or not isfinite(clean_per100) or not isfinite(accrued_per100):
        raise DomainError("price", "pricing results must be finite")

    scale = spec.face_value / 100.0
    dirty_amount = dirty_per100 * scale
    clean_amount = clean_per100 * scale
    accrued_amount = accrued_per100 * scale

    if abs(dirty_per100 - (clean_per100 + accrued_per100)) > 1e-9:
        raise DomainError("price", "dirty, clean and accrued prices violate their invariant")

    return YieldPricingResult(
        bond_id=spec.bond_id,
        dirty_per100=dirty_per100,
        clean_per100=clean_per100,
        accrued_per100=accrued_per100,
        dirty_amount=dirty_amount,
        clean_amount=clean_amount,
        accrued_amount=accrued_amount,
        yield_value=yield_float,
        compounding=convention,
        frequency=frequency,
        discount_day_count=discount_day_count,
        settlement_date=settlement_date,
        cash_flow_trace=tuple(traces),
    )
