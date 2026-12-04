"""P2 end-to-end schedule and cash-flow integration tests."""

from datetime import date

from bond_engine.models import CouponScheduleSpec, DateGeneration
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.schedule.generator import generate_coupon_schedule


def test_complete_p2_pipeline() -> None:
    spec = CouponScheduleSpec(
        bond_id="P2-INTEGRATION",
        dated_date=date(2024, 1, 15),
        maturity_date=date(2027, 1, 15),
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

    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)

    assert len(cashflows.rows) == len(schedule.periods)
    assert cashflows.rows[-1].accrual_end == spec.maturity_date
    assert sum(row.principal_per100 for row in cashflows.rows) == spec.redemption_per100
    assert cashflows.rows[-1].total_per100 == (
        cashflows.rows[-1].coupon_per100 + cashflows.rows[-1].principal_per100
    )
