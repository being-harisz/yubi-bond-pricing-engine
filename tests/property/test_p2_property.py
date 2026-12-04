"""Hypothesis property tests for P2 schedules and cash flows."""

from datetime import date, timedelta

from hypothesis import given
from hypothesis import strategies as st

from bond_engine.models import CouponScheduleSpec, DateGeneration
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.schedule.generator import generate_coupon_schedule


@st.composite
def valid_p2_specs(draw):
    coupon_rate = draw(
        st.floats(min_value=0.0, max_value=0.15, allow_nan=False, allow_infinity=False)
    )
    freq = None if coupon_rate == 0.0 else draw(st.sampled_from((1, 2, 4, 12)))
    dated = date(2018, 1, 1) + timedelta(days=draw(st.integers(0, 365 * 5)))
    maturity = dated + timedelta(days=draw(st.integers(365, 365 * 12)))
    return CouponScheduleSpec(
        bond_id="HYP-P2",
        dated_date=dated,
        maturity_date=maturity,
        coupon_frequency=freq,
        coupon_rate=coupon_rate,
        face_value=draw(
            st.floats(min_value=1.0, max_value=100000.0, allow_nan=False, allow_infinity=False)
        ),
        redemption_per100=draw(
            st.floats(min_value=50.0, max_value=150.0, allow_nan=False, allow_infinity=False)
        ),
        day_count="ACT_ACT_ICMA",
        business_day_convention="UNADJUSTED",
        calendar_id="WEEKENDS_ONLY",
        eom=draw(st.booleans()),
        date_generation=draw(st.sampled_from((DateGeneration.BACKWARD, DateGeneration.FORWARD))),
    )


@given(valid_p2_specs())
def test_schedule_invariants(spec: CouponScheduleSpec) -> None:
    schedule = generate_coupon_schedule(spec)
    boundaries = [schedule.periods[0].accrual_start]
    boundaries.extend(period.accrual_end for period in schedule.periods)
    assert all(right > left for left, right in zip(boundaries, boundaries[1:], strict=False))
    assert boundaries[0] == spec.dated_date
    assert boundaries[-1] == spec.maturity_date

    cashflows = generate_cashflows(spec, schedule)
    assert len(cashflows.rows) == len(schedule.periods)
    assert sum(row.principal_per100 for row in cashflows.rows) == spec.redemption_per100
    assert all(row.coupon_per100 >= 0.0 for row in cashflows.rows)
    assert all(
        row.total_per100 == row.coupon_per100 + row.principal_per100 for row in cashflows.rows
    )
