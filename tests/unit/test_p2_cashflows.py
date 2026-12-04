"""P2 coupon and principal cash-flow unit tests."""

from datetime import date

from bond_engine.models import CouponScheduleSpec, DateGeneration
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.schedule.generator import generate_coupon_schedule


def make_spec(**overrides):
    values = {
        "bond_id": "P2-CF",
        "dated_date": date(2024, 1, 15),
        "maturity_date": date(2027, 1, 15),
        "coupon_frequency": 1,
        "coupon_rate": 0.08,
        "face_value": 1000.0,
        "redemption_per100": 100.0,
        "day_count": "ACT_ACT_ICMA",
        "business_day_convention": "UNADJUSTED",
        "calendar_id": "WEEKENDS_ONLY",
        "eom": False,
        "date_generation": DateGeneration.BACKWARD,
    }
    values.update(overrides)
    return CouponScheduleSpec(**values)


def test_coupon_per100_is_independent_of_face_value() -> None:
    for face in (100.0, 1000.0, 5000.0):
        spec = make_spec(face_value=face)
        schedule = generate_coupon_schedule(spec)
        cashflows = generate_cashflows(spec, schedule)
        coupons = [row.coupon_per100 for row in cashflows.rows]
        if face == 100.0:
            baseline = coupons
        assert coupons == baseline


def test_currency_cashflows_scale_by_face_over_100() -> None:
    spec = make_spec(face_value=1000.0)
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    for row in cashflows.rows:
        assert row.coupon_amount == row.coupon_per100 * 10.0
        assert row.principal_amount == row.principal_per100 * 10.0
        assert row.total_amount == row.total_per100 * 10.0


def test_principal_occurs_once_and_combines_on_maturity() -> None:
    spec = make_spec(redemption_per100=105.0)
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    assert sum(row.principal_per100 for row in cashflows.rows) == 105.0
    maturity = cashflows.rows[-1]
    assert maturity.principal_per100 == 105.0
    assert maturity.total_per100 == maturity.coupon_per100 + 105.0


def test_coupon_formula_is_exact_per100_formula() -> None:
    spec = make_spec(coupon_frequency=1, coupon_rate=0.08)
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    assert [row.coupon_per100 for row in cashflows.rows] == [8.0, 8.0, 8.0]
    assert cashflows.rows[-1].total_per100 == 108.0
    assert sum(row.principal_per100 for row in cashflows.rows) == 100.0


def test_zero_coupon_exactly_one_maturity_row() -> None:
    spec = make_spec(coupon_rate=0.0, coupon_frequency=None, redemption_per100=100.0)
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    assert len(cashflows.rows) == 1
    row = cashflows.rows[0]
    assert row.coupon_per100 == 0.0
    assert row.principal_per100 == 100.0
    assert row.total_per100 == 100.0
    assert row.payment_date_unadjusted == spec.maturity_date
