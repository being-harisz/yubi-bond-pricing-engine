"""Pure P2 coupon and principal cash-flow generation."""

from __future__ import annotations

import math

from bond_engine.conventions.day_count import year_fraction
from bond_engine.errors import ValidationError
from bond_engine.models import (
    CouponCashFlowRow,
    CouponCashFlowSchedule,
    CouponSchedule,
    CouponScheduleSpec,
)


def generate_cashflows(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
) -> CouponCashFlowSchedule:
    """Generate coupon and redemption cash flows without settlement or discounting.

    Coupon per 100 is independent of face value:
    ``100.0 * coupon_rate * year_fraction``.
    Currency fields scale by ``face_value / 100``.
    """
    if not math.isfinite(spec.face_value) or spec.face_value <= 0:
        raise ValidationError("face_value", "face value must be finite and greater than zero")
    if not math.isfinite(spec.coupon_rate) or spec.coupon_rate < 0:
        raise ValidationError("coupon_rate", "coupon rate must be finite and non-negative")
    if not math.isfinite(spec.redemption_per100) or spec.redemption_per100 <= 0:
        raise ValidationError(
            "redemption_per100", "redemption per 100 must be finite and greater than zero"
        )

    rows: list[CouponCashFlowRow] = []
    for index, period in enumerate(schedule.periods):
        if spec.coupon_rate == 0:
            coupon_per100 = 0.0
        else:
            year_fraction_value = year_fraction(
                spec.day_count,
                period.accrual_start,
                period.accrual_end,
                ref_periods=[(period.reference_start, period.reference_end)],
                freq=spec.coupon_frequency,
            )
            coupon_per100 = 100.0 * spec.coupon_rate * year_fraction_value

        is_maturity = index == len(schedule.periods) - 1
        principal_per100 = spec.redemption_per100 if is_maturity else 0.0
        total_per100 = coupon_per100 + principal_per100

        scale = spec.face_value / 100.0
        rows.append(
            CouponCashFlowRow(
                period_number=period.period_number,
                accrual_start=period.accrual_start,
                accrual_end=period.accrual_end,
                payment_date_unadjusted=period.payment_date_unadjusted,
                payment_date=period.payment_date,
                coupon_per100=coupon_per100,
                principal_per100=principal_per100,
                total_per100=total_per100,
                coupon_amount=coupon_per100 * scale,
                principal_amount=principal_per100 * scale,
                total_amount=total_per100 * scale,
            )
        )

    return CouponCashFlowSchedule(
        bond_id=spec.bond_id,
        face_value=spec.face_value,
        coupon_rate=spec.coupon_rate,
        redemption_per100=spec.redemption_per100,
        rows=tuple(rows),
    )
