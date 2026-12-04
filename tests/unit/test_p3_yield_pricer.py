"""P3 Mode A yield-based pricing tests including the Appendix A golden example."""

from datetime import date

import pytest

from bond_engine.models import Compounding, CouponScheduleSpec, DateGeneration
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.compounding import discount_factor
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.schedule.generator import generate_coupon_schedule
from tests.oracle.decimal_pricing import (
    periodic_dirty_price_decimal,
    periodic_dirty_price_times_decimal,
    street_dirty_price_decimal,
)


def golden_spec(face_value: float = 1000.0) -> CouponScheduleSpec:
    return CouponScheduleSpec(
        bond_id="GOLD-1",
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


def golden_price(face_value: float = 1000.0, yield_value: float = 0.10, trace: bool = False):
    spec = golden_spec(face_value)
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    return (
        spec,
        schedule,
        cashflows,
        price_yield(
            spec,
            schedule,
            cashflows,
            date(2026, 1, 15),
            yield_value,
            Compounding.PERIODIC,
            1,
            "ACT_ACT_ICMA",
            trace=trace,
        ),
    )


def test_appendix_a_golden_example() -> None:
    _, _, _, result = golden_price()
    from decimal import Decimal

    oracle_dirty = periodic_dirty_price_decimal(
        [(1, Decimal("8")), (2, Decimal("8")), (3, Decimal("108"))],
        Decimal("0.10"),
        1,
    )
    expected_per100 = float(oracle_dirty)
    assert abs(result.dirty_per100 - expected_per100) <= 1e-10
    assert abs(result.clean_per100 - expected_per100) <= 1e-10
    assert abs(result.dirty_amount - expected_per100 * 10.0) <= 1e-9
    assert result.accrued_per100 == 0.0


def test_dirty_clean_accrued_invariant() -> None:
    _, _, _, result = golden_price()
    assert result.dirty_per100 == pytest.approx(result.clean_per100 + result.accrued_per100)
    assert result.dirty_amount == pytest.approx(result.dirty_per100 * 10.0)


def test_face_value_invariance() -> None:
    _, _, _, low = golden_price(100.0)
    _, _, _, medium = golden_price(1000.0)
    _, _, _, high = golden_price(7500.0)
    assert low.dirty_per100 == pytest.approx(medium.dirty_per100)
    assert medium.dirty_per100 == pytest.approx(high.dirty_per100)
    assert low.dirty_amount == pytest.approx(medium.dirty_amount / 10.0)


def test_yield_monotonicity() -> None:
    _, _, _, y9 = golden_price(yield_value=0.09)
    _, _, _, y10 = golden_price(yield_value=0.10)
    assert y9.dirty_per100 > y10.dirty_per100


def test_par_on_coupon_date() -> None:
    spec, schedule, cashflows, result = golden_price(yield_value=0.08)
    assert result.clean_per100 == pytest.approx(100.0, abs=1e-10)


def test_trace_has_live_cash_flows_and_finite_values() -> None:
    _, _, _, result = golden_price(trace=True)
    assert len(result.cash_flow_trace) == 3
    assert all(row.discount_factor > 0 for row in result.cash_flow_trace)
    assert all(row.discount_time > 0 for row in result.cash_flow_trace)
    trace_total = sum(row.present_value_per100 for row in result.cash_flow_trace)
    assert abs(result.dirty_per100 - trace_total) <= 1e-12


def test_zero_coupon_pricing() -> None:
    spec = CouponScheduleSpec(
        bond_id="ZERO",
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
    result = price_yield(
        spec, schedule, cashflows, date(2026, 1, 15), 0.05, Compounding.PERIODIC, 1, "ACT_ACT_ICMA"
    )
    assert result.dirty_per100 > 0
    assert result.accrued_per100 == 0.0


def test_street_formula_decimal_cross_check() -> None:
    from decimal import Decimal

    _, _, _, result = golden_price(yield_value=0.10)
    oracle_dirty = street_dirty_price_decimal(
        Decimal("8"),
        Decimal("100"),
        1,
        3,
        Decimal("0.10"),
    )
    assert abs(result.dirty_per100 - float(oracle_dirty)) <= 1e-10


def test_irregular_cashflow_decimal_oracle() -> None:
    from decimal import Decimal

    spec = CouponScheduleSpec(
        bond_id="IRREGULAR",
        dated_date=date(2024, 9, 15),
        maturity_date=date(2026, 1, 15),
        coupon_frequency=2,
        coupon_rate=0.08,
        face_value=1000.0,
        redemption_per100=100.0,
        day_count="ACT_365F",
        business_day_convention="UNADJUSTED",
        calendar_id="WEEKENDS_ONLY",
        eom=False,
        date_generation=DateGeneration.BACKWARD,
        first_coupon_date=date(2025, 1, 15),
    )
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    settlement = date(2024, 9, 15)
    result = price_yield(
        spec,
        schedule,
        cashflows,
        settlement,
        0.07,
        Compounding.PERIODIC,
        2,
        "ACT_365F",
    )

    times_and_amounts = []
    for row in cashflows.rows:
        time = Decimal((row.payment_date_unadjusted - settlement).days) / Decimal("365")
        times_and_amounts.append((time, Decimal(str(row.total_per100))))
    oracle = periodic_dirty_price_times_decimal(times_and_amounts, Decimal("0.07"), 2)
    assert abs(result.dirty_per100 - float(oracle)) <= 1e-10


def test_discount_factor_is_one_at_settlement() -> None:
    assert discount_factor(Compounding.PERIODIC, 0.10, 0.0, 1) == 1.0
