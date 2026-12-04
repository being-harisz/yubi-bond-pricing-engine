"""P6 parallel-bump curve risk measures."""

from __future__ import annotations

import math
from datetime import date

from bond_engine.errors import ValidationError
from bond_engine.models import (
    CouponCashFlowSchedule,
    CouponSchedule,
    CouponScheduleSpec,
    CurveRiskResult,
)
from bond_engine.pricing.curve import ZeroCurve
from bond_engine.pricing.curve_pricer import price_bond_with_curve


def calculate_curve_risk(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    curve: ZeroCurve,
    *,
    bump_bp: float = 1.0,
) -> CurveRiskResult:
    """Return parallel-bump curve duration, convexity and DV01.

    Duration and convexity are per decimal unit of shifted zero-rate parallel moves.
    DV01 is positive for a normal positive-duration bond per 100 face and is
    scaled separately to actual currency amount.
    """
    if not math.isfinite(float(bump_bp)) or bump_bp <= 0:
        raise ValidationError("bump_bp", "bump_bp must be positive and finite")

    h = float(bump_bp) * 1e-4
    base = price_bond_with_curve(spec, schedule, cashflows, settlement_date, curve).dirty_per100
    down = price_bond_with_curve(
        spec, schedule, cashflows, settlement_date, curve.shifted(-h)
    ).dirty_per100
    up = price_bond_with_curve(
        spec, schedule, cashflows, settlement_date, curve.shifted(h)
    ).dirty_per100

    effective_duration = (down - up) / (2.0 * base * h)
    convexity = (up + down - 2.0 * base) / (base * h * h)
    dv01_per100 = (down - up) / 2.0
    dv01_amount = dv01_per100 * spec.face_value / 100.0
    return CurveRiskResult(
        effective_duration=effective_duration,
        convexity=convexity,
        dv01_per100=dv01_per100,
        dv01_amount=dv01_amount,
        bump_bp=bump_bp,
    )


def calculate_curve_dv01(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    curve: ZeroCurve,
    *,
    bump_bp: float = 1.0,
) -> tuple[float, float]:
    """Return parallel-bump DV01 as (per 100, actual currency amount)."""
    risk = calculate_curve_risk(spec, schedule, cashflows, settlement_date, curve, bump_bp=bump_bp)
    return risk.dv01_per100, risk.dv01_amount
