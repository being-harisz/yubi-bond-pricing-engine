"""P6 Mode B curve-based bond pricing."""

from __future__ import annotations

import math
from datetime import date
from math import fsum

from bond_engine.errors import NoMarketDataError, ValidationError
from bond_engine.models import (
    CouponCashFlowSchedule,
    CouponSchedule,
    CouponScheduleSpec,
    CurveCashFlowTrace,
    CurvePricingResult,
)
from bond_engine.pricing.accrued import split_cashflows
from bond_engine.pricing.curve import ZeroCurve


def price_bond_with_curve(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    curve: ZeroCurve,
    *,
    trace: bool = False,
) -> CurvePricingResult:
    """Price live cash flows from independent curve discount factors.

    `dirty_per100` is per 100 face; `dirty_amount` scales by face_value / 100.
    """
    if not isinstance(settlement_date, date):
        raise ValidationError("settlement_date", "settlement date must be a date")
    if settlement_date < spec.dated_date:
        raise ValidationError("settlement_date", "settlement cannot be before dated date")
    if settlement_date > spec.maturity_date:
        raise ValidationError("settlement_date", "settlement cannot be after maturity")
    if curve.as_of_date is not None and curve.as_of_date > settlement_date:
        raise NoMarketDataError(
            "as_of_date", "curve as-of date must be on or before settlement date"
        )

    live_pairs, accrued = split_cashflows(spec, schedule, cashflows, settlement_date)
    if curve.as_of_date is not None:
        settlement_curve_time = curve.time_for_date(settlement_date)
    else:
        settlement_curve_time = 0.0
    settlement_df = curve.discount_factor_at(settlement_curve_time)

    pv_values: list[float] = []
    traces: list[CurveCashFlowTrace] = []
    for period, row in live_pairs:
        if curve.as_of_date is not None:
            curve_time = curve.time_for_date(period.payment_date)
        else:
            curve_time = (period.payment_date - settlement_date).days / 365.0
        time_to_payment = (period.payment_date - settlement_date).days / 365.0
        absolute_df = curve.discount_factor_at(curve_time)
        df = absolute_df / settlement_df
        zero_rate = curve.zero_rate_at(curve_time)
        pv = row.total_per100 * df
        pv_values.append(pv)

        if trace:
            traces.append(
                CurveCashFlowTrace(
                    period_number=period.period_number,
                    payment_date=period.payment_date,
                    coupon_per100=row.coupon_per100,
                    principal_per100=row.principal_per100,
                    total_per100=row.total_per100,
                    time_to_payment=time_to_payment,
                    curve_time=curve_time,
                    zero_rate=zero_rate,
                    discount_factor=df,
                    present_value_per100=pv,
                )
            )

    dirty = fsum(pv_values)
    clean = dirty - accrued
    if not all(math.isfinite(value) for value in (dirty, clean, accrued)):
        raise ValidationError("curve_price", "curve pricing results must be finite")

    scale = spec.face_value / 100.0
    return CurvePricingResult(
        bond_id=spec.bond_id,
        dirty_per100=dirty,
        clean_per100=clean,
        accrued_per100=accrued,
        dirty_amount=dirty * scale,
        clean_amount=clean * scale,
        accrued_amount=accrued * scale,
        settlement_date=settlement_date,
        cash_flow_trace=tuple(traces),
    )
