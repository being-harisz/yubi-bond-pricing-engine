"""P3 settlement cash-flow filtering and accrued-interest integration."""

from __future__ import annotations

from datetime import date

from bond_engine.conventions.day_count import year_fraction
from bond_engine.errors import ValidationError
from bond_engine.models import CouponCashFlowSchedule, CouponSchedule, CouponScheduleSpec


def split_cashflows(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
) -> tuple[list[tuple[object, object]], float]:
    """Return live P2 period/cash-flow pairs and accrued interest per 100.

    A payment is live only when its adjusted payment date is strictly after settlement.
    Accrual boundaries remain unadjusted and are never changed by payment adjustment.
    """
    if settlement_date < spec.dated_date:
        raise ValidationError("settlement_date", "settlement cannot be before dated date")
    if settlement_date > spec.maturity_date:
        raise ValidationError("settlement_date", "settlement cannot be after maturity")

    live_pairs: list[tuple[object, object]] = []
    for period, row in zip(schedule.periods, cashflows.rows, strict=True):
        if period.payment_date > settlement_date:
            live_pairs.append((period, row))

    if not live_pairs:
        raise ValidationError("settlement_date", "bond has matured at settlement")

    first_period = live_pairs[0][0]
    if settlement_date <= first_period.accrual_start:
        accrued_yf = 0.0
    else:
        accrued_end = min(settlement_date, first_period.accrual_end)
        accrued_yf = year_fraction(
            spec.day_count,
            first_period.accrual_start,
            accrued_end,
            ref_periods=[(first_period.reference_start, first_period.reference_end)],
            freq=spec.coupon_frequency,
        )

    if spec.coupon_rate == 0 or spec.coupon_frequency is None:
        accrued_per100 = 0.0
    else:
        accrued_per100 = 100.0 * spec.coupon_rate * accrued_yf
    if accrued_per100 < -1e-12:
        raise ValidationError("accrued", "accrued interest cannot be negative")
    return live_pairs, accrued_per100
