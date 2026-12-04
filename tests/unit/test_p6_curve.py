"""P6 zero curve, curve pricing and curve risk tests."""

from datetime import date

import pytest

from bond_engine.errors import ExtrapolationError, ValidationError
from bond_engine.models import (
    Compounding,
    CouponScheduleSpec,
    DateGeneration,
)
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.curve import (
    CurveNode,
    ExtrapolationPolicy,
    InterpolationMethod,
    ZeroCurve,
)
from bond_engine.pricing.curve_pricer import price_bond_with_curve
from bond_engine.risk.curve_risk import calculate_curve_risk
from bond_engine.schedule.generator import generate_coupon_schedule


def coupon_setup(face_value: float = 1000.0):
    spec = CouponScheduleSpec(
        bond_id="P6-COUPON",
        dated_date=date(2026, 1, 15),
        maturity_date=date(2029, 1, 15),
        coupon_frequency=1,
        coupon_rate=0.08,
        face_value=face_value,
        redemption_per100=100.0,
        day_count="ACT_ACT_ICMA",
        business_day_convention="UNADJUSTED",
        calendar_id="WEEKENDS_ONLY",
        eom=False,
        date_generation=DateGeneration.BACKWARD,
    )
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    return spec, schedule, cashflows


def zero_coupon_setup(face_value: float = 1000.0):
    spec = CouponScheduleSpec(
        bond_id="P6-ZERO",
        dated_date=date(2026, 1, 15),
        maturity_date=date(2029, 1, 15),
        coupon_frequency=None,
        coupon_rate=0.0,
        face_value=1000.0 if face_value == 1000.0 else face_value,
        redemption_per100=100.0,
        day_count="ACT_ACT_ICMA",
        business_day_convention="UNADJUSTED",
        calendar_id="WEEKENDS_ONLY",
        eom=False,
        date_generation=DateGeneration.BACKWARD,
    )
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    return spec, schedule, cashflows


def test_known_continuous_node_and_negative_rate() -> None:
    import math

    curve = ZeroCurve(
        [CurveNode(time=1.0, zero_rate=-0.01), CurveNode(time=2.0, zero_rate=0.02)],
        extrapolation=ExtrapolationPolicy.ERROR,
    )
    assert curve.discount_factor_at(1.0) == pytest.approx(math.exp(0.01), rel=1e-12)
    assert curve.zero_rate_at(1.0) == pytest.approx(-0.01)


def test_linear_zero_and_log_linear_df_interpolation() -> None:
    curve_linear = ZeroCurve(
        [(1.0, 0.02), (3.0, 0.06)],
        interpolation=InterpolationMethod.LINEAR_ZERO,
    )
    assert curve_linear.zero_rate_at(2.0) == pytest.approx(0.04)

    curve_log = ZeroCurve(
        [(1.0, 0.02), (3.0, 0.06)],
        interpolation=InterpolationMethod.LOG_LINEAR_DF,
    )
    expected_df = (curve_log.discount_factor_at(1.0) * curve_log.discount_factor_at(3.0)) ** 0.5
    assert curve_log.discount_factor_at(2.0) == pytest.approx(expected_df, rel=1e-12)


def test_extrapolation_error_flat_zero_and_flat_forward() -> None:
    nodes = [(1.0, 0.02), (2.0, 0.04)]
    reject = ZeroCurve(nodes, extrapolation="ERROR")
    with pytest.raises(ExtrapolationError):
        reject.discount_factor_at(3.0)

    flat = ZeroCurve(nodes, extrapolation="FLAT_ZERO")
    assert flat.zero_rate_at(3.0) == pytest.approx(0.04)
    assert flat.discount_factor_at(3.0) == pytest.approx(__import__("math").exp(-0.04 * 3.0))

    forward = ZeroCurve(nodes, extrapolation="FLAT_FORWARD")
    assert forward.discount_factor_at(3.0) > 0


@pytest.mark.parametrize(
    "bad_nodes",
    [
        [],
        [(1.0, 0.03), (1.0, 0.04)],
        [(1.0, float("inf"))],
    ],
)
def test_invalid_curves(bad_nodes) -> None:
    with pytest.raises(ValidationError):
        ZeroCurve(bad_nodes)


def test_flat_curve_coupon_pricing_trace_and_face_scaling() -> None:
    spec, schedule, cashflows = coupon_setup(1000.0)
    curve = ZeroCurve(
        [CurveNode(time=0.0, zero_rate=0.05), CurveNode(time=5.0, zero_rate=0.05)],
        extrapolation="FLAT_ZERO",
    )
    settlement = date(2026, 1, 15)
    result = price_bond_with_curve(spec, schedule, cashflows, settlement, curve, trace=True)
    assert result.dirty_per100 > 0
    assert result.clean_per100 == pytest.approx(result.dirty_per100 - result.accrued_per100)
    assert result.dirty_amount == pytest.approx(result.dirty_per100 * 10.0)
    assert len(result.cash_flow_trace) == 3
    assert all(row.discount_factor > 0 for row in result.cash_flow_trace)


def test_zero_coupon_pricing_redeems_at_curve_present_value() -> None:
    spec, schedule, cashflows = zero_coupon_setup()
    curve = ZeroCurve(
        [CurveNode(time=0.0, zero_rate=0.05), CurveNode(time=5.0, zero_rate=0.05)],
        extrapolation="FLAT_ZERO",
    )
    result = price_bond_with_curve(spec, schedule, cashflows, date(2026, 1, 15), curve)
    import math

    time_years = (date(2029, 1, 15) - date(2026, 1, 15)).days / 365.0
    expected = 100.0 * math.exp(-0.05 * time_years)
    assert result.dirty_per100 == pytest.approx(expected, rel=1e-12)


def test_date_based_curve_settlement_ratio() -> None:
    spec, schedule, cashflows = coupon_setup()
    curve = ZeroCurve(
        [
            CurveNode(maturity_date=date(2026, 1, 15), zero_rate=0.05),
            CurveNode(maturity_date=date(2029, 1, 15), zero_rate=0.05),
        ],
        as_of_date=date(2026, 1, 15),
        extrapolation="FLAT_ZERO",
    )
    result = price_bond_with_curve(spec, schedule, cashflows, date(2026, 1, 15), curve)
    assert result.dirty_per100 > 0


def test_periodic_curve_node_discount_factor() -> None:
    curve = ZeroCurve(
        [CurveNode(time=1.0, zero_rate=0.05)],
        compounding=Compounding.PERIODIC,
        frequency=2,
    )
    assert curve.discount_factor_at(1.0) == pytest.approx(1.025**-2)


def test_one_node_flat_forward_and_maturity_settlement_boundary() -> None:
    import math

    one_node = ZeroCurve(
        [CurveNode(time=1.0, zero_rate=0.05)],
        extrapolation="FLAT_FORWARD",
    )
    assert one_node.zero_rate_at(3.0) == pytest.approx(0.05)
    assert one_node.discount_factor_at(3.0) == pytest.approx(math.exp(-0.15))

    spec, schedule, cashflows = coupon_setup()
    with pytest.raises(ValidationError):
        price_bond_with_curve(
            spec,
            schedule,
            cashflows,
            spec.maturity_date,
            one_node,
        )


def test_multi_node_flat_forward_is_independent_continuous_formula() -> None:
    import math

    curve = ZeroCurve(
        [(1.0, 0.02), (2.0, 0.04)],
        compounding=Compounding.CONTINUOUS,
        extrapolation="FLAT_FORWARD",
    )
    expected = math.exp(-0.14)
    assert curve.discount_factor_at(3.0) == pytest.approx(expected, rel=1e-12)


def test_curve_risk_against_down_up_bumps() -> None:
    spec, schedule, cashflows = coupon_setup()
    curve = ZeroCurve(
        [CurveNode(time=0.0, zero_rate=0.05), CurveNode(time=5.0, zero_rate=0.05)],
        extrapolation="FLAT_ZERO",
    )
    settlement = date(2026, 1, 15)
    base = price_bond_with_curve(spec, schedule, cashflows, settlement, curve).dirty_per100
    h = 1e-4
    down = price_bond_with_curve(
        spec, schedule, cashflows, settlement, curve.shifted(-h)
    ).dirty_per100
    up = price_bond_with_curve(spec, schedule, cashflows, settlement, curve.shifted(h)).dirty_per100
    risk = calculate_curve_risk(spec, schedule, cashflows, settlement, curve, bump_bp=1.0)
    assert risk.effective_duration == pytest.approx((down - up) / (2.0 * base * h))
    assert risk.convexity == pytest.approx((up + down - 2.0 * base) / (base * h * h))
    assert risk.dv01_per100 == pytest.approx((down - up) / 2.0)
    assert risk.dv01_amount == pytest.approx(risk.dv01_per100 * 10.0)
