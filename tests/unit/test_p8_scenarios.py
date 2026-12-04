"""P8 elasticity and scenario-analysis tests."""

from datetime import date

import pytest

from bond_engine.demand.scenarios import (
    analyze_coupon_sensitivity,
    analyze_curve_scenarios,
    analyze_maturity_sensitivity,
    analyze_yield_sensitivity,
    calculate_coupon_price_elasticity,
    calculate_yield_price_elasticity,
)
from bond_engine.errors import ValidationError
from bond_engine.models import (
    Compounding,
    CouponScheduleSpec,
    DateGeneration,
)
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.curve import CurveNode, ZeroCurve
from bond_engine.pricing.curve_pricer import price_bond_with_curve
from bond_engine.schedule.generator import generate_coupon_schedule


def setup_spec():
    spec = CouponScheduleSpec(
        bond_id="P8-GOLD",
        dated_date=date(2026, 1, 15),
        maturity_date=date(2029, 1, 15),
        coupon_frequency=1,
        coupon_rate=0.08,
        face_value=1000.0,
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


def test_yield_positive_negative_and_bp_shocks() -> None:
    spec, schedule, cashflows = setup_spec()
    settlement = date(2026, 1, 15)
    scenarios = analyze_yield_sensitivity(
        spec,
        schedule,
        cashflows,
        settlement,
        0.10,
        yield_shocks_bp=[-100, 0, 100],
        compounding=Compounding.PERIODIC,
        frequency=1,
    )
    assert [round(row.shock_bp) for row in scenarios] == [-100, 0, 100]
    assert scenarios[0].price_change_per100 > 0
    assert scenarios[2].price_change_per100 < 0
    assert scenarios[1].price_change_per100 == pytest.approx(0.0)


def test_yield_duration_convexity_approximation_errors() -> None:
    spec, schedule, cashflows = setup_spec()
    settlement = date(2026, 1, 15)
    scenarios = analyze_yield_sensitivity(
        spec,
        schedule,
        cashflows,
        settlement,
        0.10,
        [-0.001, 0.001],
        compounding="PERIODIC",
        frequency=1,
    )
    for scenario in scenarios:
        assert scenario.duration_error_per100 == pytest.approx(
            scenario.duration_approx_per100 - scenario.price_change_per100
        )
        assert scenario.convexity_error_per100 == pytest.approx(
            scenario.convexity_approx_per100 - scenario.price_change_per100
        )


def test_yield_extreme_zero_and_invalid_shocks() -> None:
    spec, schedule, cashflows = setup_spec()
    settlement = date(2026, 1, 15)
    scenarios = analyze_yield_sensitivity(
        spec,
        schedule,
        cashflows,
        settlement,
        0.10,
        [-0.7, 0.0, 0.7],
        compounding=Compounding.PERIODIC,
    )
    assert len(scenarios) == 3
    with pytest.raises(ValidationError):
        analyze_yield_sensitivity(
            spec,
            schedule,
            cashflows,
            settlement,
            0.10,
            [float("nan")],
        )


def test_coupon_scenarios_rebuild_cashflows_and_preserve_original() -> None:
    spec, schedule, _ = setup_spec()
    original_coupon = spec.coupon_rate
    settlement = date(2026, 1, 15)
    scenarios = analyze_coupon_sensitivity(
        spec,
        settlement,
        0.08,
        coupon_shocks_bp=[-200, 200],
        base_yield=0.10,
        frequency=1,
    )
    assert scenarios[0].coupon_rate == pytest.approx(0.06)
    assert scenarios[1].coupon_rate == pytest.approx(0.10)
    assert spec.coupon_rate == original_coupon
    assert len(schedule.periods) == 3


def test_coupon_zero_frequency_and_invalid_frequency() -> None:
    spec, _, _ = setup_spec()
    scenarios = analyze_coupon_sensitivity(
        spec,
        date(2026, 1, 15),
        0.08,
        coupon_rates=[0.0, 0.09],
        base_yield=0.10,
    )
    assert scenarios[0].coupon_frequency is None
    assert scenarios[1].coupon_frequency == 1
    with pytest.raises(ValidationError):
        analyze_coupon_sensitivity(
            spec,
            date(2026, 1, 15),
            0.08,
            coupon_rates=[0.09],
            frequency=3,
        )


def test_maturity_scenarios_are_independent_and_original_is_immutable() -> None:
    spec, _, _ = setup_spec()
    original_maturity = spec.maturity_date
    scenarios = analyze_maturity_sensitivity(
        spec,
        date(2026, 1, 15),
        maturity_days=[-365, 365],
        base_yield=0.10,
        frequency=1,
    )
    assert scenarios[0].maturity_change_days == -365
    assert scenarios[1].maturity_change_days == 365
    assert spec.maturity_date == original_maturity
    with pytest.raises(ValidationError):
        analyze_maturity_sensitivity(
            spec,
            date(2026, 1, 15),
            maturity_dates=[spec.dated_date],
        )


def test_curve_scenarios_parallel_shifts_are_independent() -> None:
    spec, schedule, cashflows = setup_spec()
    settlement = date(2026, 1, 15)
    curve = ZeroCurve(
        [CurveNode(time=0.0, zero_rate=0.05), CurveNode(time=5.0, zero_rate=0.05)],
        extrapolation="FLAT_ZERO",
    )
    original_nodes = tuple(curve.nodes)
    scenarios = analyze_curve_scenarios(
        spec,
        schedule,
        cashflows,
        settlement,
        curve,
        shifts_bp=[-100, 0, 100],
    )
    assert [round(row.shock_bp) for row in scenarios] == [-100, 0, 100]
    assert scenarios[0].price_change_per100 > 0
    assert scenarios[2].price_change_per100 < 0
    assert tuple(curve.nodes) == original_nodes


def test_curve_zero_shift_and_implied_negative_yield_sensitivity() -> None:
    spec, schedule, cashflows = setup_spec()
    settlement = date(2026, 1, 15)
    curve = ZeroCurve(
        [(0.0, 0.05), (5.0, 0.05)],
        extrapolation="FLAT_ZERO",
    )
    base = price_bond_with_curve(spec, schedule, cashflows, settlement, curve)
    scenarios = analyze_curve_scenarios(
        spec,
        schedule,
        cashflows,
        settlement,
        curve,
        [0.0, 0.01],
    )
    assert scenarios[0].price_change_per100 == pytest.approx(0.0)
    assert scenarios[1].dirty_per100 != pytest.approx(base.dirty_per100)


def test_yield_and_coupon_finite_difference_elasticities() -> None:
    yield_elasticity = calculate_yield_price_elasticity(100.0, 99.0, 0.10, 0.11)
    assert yield_elasticity == pytest.approx(-0.1)
    coupon_elasticity = calculate_coupon_price_elasticity(100.0, 105.0, 0.08, 0.09)
    assert coupon_elasticity == pytest.approx(0.4)
    assert calculate_coupon_price_elasticity(100.0, 100.0, 0.0, 0.01) is None


def test_coupon_scenarios_match_independent_annual_decimal_formula() -> None:
    from decimal import Decimal, getcontext

    getcontext().prec = 40
    spec, _, _ = setup_spec()
    scenarios = analyze_coupon_sensitivity(
        spec,
        date(2026, 1, 15),
        0.08,
        coupon_rates=[0.06, 0.10],
        base_yield=0.10,
    )

    base_coupon = Decimal("0.08")
    yield_decimal = Decimal("0.10")
    for scenario in scenarios:
        coupon_decimal = Decimal(str(scenario.coupon_rate))
        independent = Decimal("0")
        base_annual = Decimal("1") + yield_decimal
        for year in range(1, 4):
            amount = coupon_decimal * Decimal("100")
            if year == 3:
                amount += Decimal("100")
            independent += amount * (base_annual ** (-year))
        assert scenario.dirty_per100 == pytest.approx(float(independent), abs=1e-10)
        assert scenario.coupon_change_decimal == pytest.approx(
            float(coupon_decimal - base_coupon), abs=1e-14
        )


def test_maturity_scenario_matches_independent_regular_two_year_formula() -> None:
    from decimal import Decimal

    spec, _, _ = setup_spec()
    maturity = date(2028, 1, 15)
    scenarios = analyze_maturity_sensitivity(
        spec,
        date(2026, 1, 15),
        maturity_dates=[maturity],
        base_yield=0.10,
    )
    coupon = Decimal("8")
    base = Decimal("1.10")
    independent = coupon / base + (coupon + Decimal("100")) / (base**2)
    assert scenarios[0].dirty_per100 == pytest.approx(float(independent), abs=1e-10)
