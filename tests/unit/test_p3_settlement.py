"""P3 settlement filtering and accrued-interest tests."""

from datetime import date

from bond_engine.models import Compounding, CouponScheduleSpec, DateGeneration
from bond_engine.pricing.accrued import split_cashflows
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.schedule.generator import generate_coupon_schedule


def semiannual_spec() -> CouponScheduleSpec:
    return CouponScheduleSpec(
        bond_id="SETTLE-1",
        dated_date=date(2024, 1, 15),
        maturity_date=date(2026, 1, 15),
        coupon_frequency=2,
        coupon_rate=0.08,
        face_value=1000.0,
        redemption_per100=100.0,
        day_count="ACT_ACT_ICMA",
        business_day_convention="UNADJUSTED",
        calendar_id="WEEKENDS_ONLY",
        eom=False,
        date_generation=DateGeneration.BACKWARD,
    )


def test_settlement_filters_only_adjusted_payment_dates() -> None:
    spec = semiannual_spec()
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)

    live, accrued = split_cashflows(spec, schedule, cashflows, date(2025, 7, 16))
    assert len(live) == 1
    assert live[0][0].payment_date == date(2026, 1, 15)
    assert accrued > 0.0


def test_accrued_zero_on_coupon_date() -> None:
    spec = semiannual_spec()
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    _, coupon_date_accrued = split_cashflows(spec, schedule, cashflows, date(2025, 1, 15))
    assert coupon_date_accrued == 0.0


def test_holiday_shifted_payment_remains_live_after_unadjusted_end() -> None:
    spec = CouponScheduleSpec(
        bond_id="HOLIDAY-GAP",
        dated_date=date(2025, 7, 26),
        maturity_date=date(2026, 1, 26),
        coupon_frequency=2,
        coupon_rate=0.08,
        face_value=1000.0,
        redemption_per100=100.0,
        day_count="ACT_ACT_ICMA",
        business_day_convention="FOLLOWING",
        calendar_id="IN",
        eom=False,
        date_generation=DateGeneration.BACKWARD,
    )
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)

    settlement = date(2026, 1, 26)
    live, accrued = split_cashflows(spec, schedule, cashflows, settlement)
    assert len(live) == 1
    assert live[0][0].payment_date == date(2026, 1, 27)
    assert accrued > 0.0


def test_settlement_filtering_changes_no_accrual_boundaries() -> None:
    spec = semiannual_spec()
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    original_end = schedule.periods[0].accrual_end

    split_cashflows(spec, schedule, cashflows, date(2025, 1, 16))
    assert schedule.periods[0].accrual_end == original_end


def test_pricing_on_mid_coupon_settlement() -> None:
    spec = semiannual_spec()
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    result = price_yield(
        spec,
        schedule,
        cashflows,
        date(2025, 1, 16),
        0.08,
        Compounding.PERIODIC,
        2,
        "ACT_ACT_ICMA",
    )
    assert result.accrued_per100 > 0.0
    assert abs(result.dirty_per100 - (result.clean_per100 + result.accrued_per100)) <= 1e-9
