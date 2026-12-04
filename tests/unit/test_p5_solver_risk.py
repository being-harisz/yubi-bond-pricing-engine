"""P5 yield-solver and analytic-risk tests."""

from datetime import date

import pytest

from bond_engine.errors import SolverNoBracketError
from bond_engine.models import Compounding, CouponScheduleSpec, DateGeneration
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.pricing.yield_solver import solve_ytm
from bond_engine.risk.yield_risk import (
    calculate_analytic_risk,
    calculate_dv01,
    calculate_macaulay_duration,
)
from bond_engine.schedule.generator import generate_coupon_schedule


def golden_setup(face_value: float = 1000.0):
    spec = CouponScheduleSpec(
        bond_id="P5-GOLD",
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


@pytest.mark.parametrize(
    ("compounding", "frequency"),
    [
        (Compounding.PERIODIC, 1),
        (Compounding.CONTINUOUS, None),
        (Compounding.SIMPLE, None),
    ],
)
def test_yield_round_trip_and_repricing(compounding, frequency) -> None:
    spec, schedule, cashflows = golden_setup()
    settlement = date(2026, 1, 15)
    priced = price_yield(
        spec,
        schedule,
        cashflows,
        settlement,
        -0.01,
        compounding,
        frequency,
        "ACT_ACT_ICMA",
    )
    solved = solve_ytm(
        spec,
        schedule,
        cashflows,
        settlement,
        priced.dirty_per100,
        "DIRTY",
        compounding,
        frequency,
        "ACT_ACT_ICMA",
    )
    assert solved.converged
    assert solved.yield_value == pytest.approx(-0.01, abs=1e-10)
    assert abs(solved.repricing_error_per100) <= 1e-10


def test_clean_and_dirty_solving_are_consistent() -> None:
    spec, schedule, cashflows = golden_setup()
    settlement = date(2026, 7, 15)
    dirty = price_yield(
        spec,
        schedule,
        cashflows,
        settlement,
        0.10,
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    )
    dirty_solved = solve_ytm(
        spec,
        schedule,
        cashflows,
        settlement,
        dirty.dirty_per100,
        "DIRTY",
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    )
    clean_solved = solve_ytm(
        spec,
        schedule,
        cashflows,
        settlement,
        dirty.clean_per100,
        "CLEAN",
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    )
    assert clean_solved.yield_value == pytest.approx(dirty_solved.yield_value, abs=1e-12)
    assert dirty_solved.yield_value == pytest.approx(0.10, abs=1e-10)


def test_analytic_risk_golden_and_finite_differences() -> None:
    spec, schedule, cashflows = golden_setup()
    settlement = date(2026, 1, 15)
    yield_value = 0.10
    risk = calculate_analytic_risk(
        spec,
        schedule,
        cashflows,
        settlement,
        yield_value,
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    )
    assert risk.macaulay_duration == pytest.approx(2.7774, rel=2e-4)
    assert risk.modified_duration == pytest.approx(2.5249, rel=2e-4)
    assert risk.convexity == pytest.approx(8.9398, rel=2e-4)
    assert risk.dv01_amount == pytest.approx(risk.dv01_per100 * 10.0)

    h = 1e-5
    p0 = price_yield(
        spec,
        schedule,
        cashflows,
        settlement,
        yield_value,
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    ).dirty_per100
    p_down = price_yield(
        spec,
        schedule,
        cashflows,
        settlement,
        yield_value - h,
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    ).dirty_per100
    p_up = price_yield(
        spec,
        schedule,
        cashflows,
        settlement,
        yield_value + h,
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    ).dirty_per100
    numeric_modified = -(p_up - p_down) / (2.0 * h * p0)
    numeric_convexity = (p_up - 2.0 * p0 + p_down) / (p0 * h * h)
    assert risk.modified_duration == pytest.approx(numeric_modified, rel=1e-6)
    assert risk.convexity == pytest.approx(numeric_convexity, rel=1e-6)


def test_dv01_against_small_yield_bump() -> None:
    spec, schedule, cashflows = golden_setup()
    settlement = date(2026, 1, 15)
    yield_value = 0.10
    dv01 = calculate_dv01(
        spec,
        schedule,
        cashflows,
        settlement,
        yield_value,
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    )
    h = 1e-4
    p_down = price_yield(
        spec,
        schedule,
        cashflows,
        settlement,
        yield_value - h,
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    ).dirty_per100
    p_up = price_yield(
        spec,
        schedule,
        cashflows,
        settlement,
        yield_value + h,
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    ).dirty_per100
    numeric_dv01 = -(p_up - p_down) / 2.0
    assert dv01.dv01_per100 == pytest.approx(numeric_dv01, rel=1e-5)


def test_zero_coupon_duration_and_no_accrued() -> None:
    spec = CouponScheduleSpec(
        bond_id="P5-ZERO",
        dated_date=date(2026, 1, 15),
        maturity_date=date(2029, 1, 15),
        coupon_frequency=None,
        coupon_rate=0.0,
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
    settlement = date(2026, 1, 15)
    macaulay = calculate_macaulay_duration(
        spec,
        schedule,
        cashflows,
        settlement,
        0.05,
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    )
    assert macaulay == pytest.approx(3.0, abs=1e-10)


def test_invalid_market_price_and_no_bracket() -> None:
    spec, schedule, cashflows = golden_setup()
    settlement = date(2026, 1, 15)
    with pytest.raises(SolverNoBracketError):
        solve_ytm(
            spec,
            schedule,
            cashflows,
            settlement,
            1.0,
            "DIRTY",
            Compounding.PERIODIC,
            1,
            "ACT_ACT_ICMA",
        )


def test_solver_max_iterations_reports_no_convergence() -> None:
    spec, schedule, cashflows = golden_setup()
    from bond_engine.errors import SolverNoConvergenceError

    with pytest.raises(SolverNoConvergenceError) as exc:
        solve_ytm(
            spec,
            schedule,
            cashflows,
            date(2026, 1, 15),
            95.02629601803153,
            "DIRTY",
            Compounding.PERIODIC,
            1,
            "ACT_ACT_ICMA",
            initial_guess=0.50,
            max_iterations=1,
        )
    assert exc.value.code == "E_SOLVER_NO_CONVERGENCE"
