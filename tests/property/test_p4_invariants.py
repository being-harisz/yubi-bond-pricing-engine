"""P4 seeded Hypothesis invariants for P0-P3 behavior."""

from datetime import date, timedelta

from hypothesis import given
from hypothesis import strategies as st

from bond_engine.models import Compounding, CouponScheduleSpec, DateGeneration
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.schedule.generator import generate_coupon_schedule


@st.composite
def valid_p4_bonds(draw):
    year = draw(st.integers(min_value=2000, max_value=2040))
    month = draw(st.sampled_from((1, 2, 3, 6, 8, 12)))
    dated = date(year, month, 1)
    maturity = dated + timedelta(days=draw(st.integers(min_value=365, max_value=365 * 20)))
    frequency = draw(st.sampled_from((1, 2, 4, 12)))
    coupon = draw(st.floats(min_value=0.0, max_value=0.15, allow_nan=False, allow_infinity=False))
    yield_value = draw(
        st.floats(min_value=-0.01, max_value=0.30, allow_nan=False, allow_infinity=False)
    )
    compounding = draw(st.sampled_from((Compounding.PERIODIC, Compounding.CONTINUOUS)))
    return (
        CouponScheduleSpec(
            bond_id="P4-HYP",
            dated_date=dated,
            maturity_date=maturity,
            coupon_frequency=None if coupon == 0 else frequency,
            coupon_rate=coupon,
            face_value=draw(st.sampled_from((100.0, 1000.0, 7500.0))),
            redemption_per100=100.0,
            day_count=draw(
                st.sampled_from(("ACT_360", "ACT_365F", "ACT_ACT_ISDA", "ACT_ACT_ICMA"))
            ),
            business_day_convention="UNADJUSTED",
            calendar_id="WEEKENDS_ONLY",
            eom=draw(st.booleans()),
            date_generation=draw(
                st.sampled_from((DateGeneration.BACKWARD, DateGeneration.FORWARD))
            ),
        ),
        yield_value,
        compounding,
    )


@given(valid_p4_bonds())
def test_p4_schedule_and_pricing_deterministic(case) -> None:
    spec, yield_value, compounding = case
    first_schedule = generate_coupon_schedule(spec)
    second_schedule = generate_coupon_schedule(spec)
    assert first_schedule == second_schedule

    boundaries = [first_schedule.periods[0].accrual_start]
    boundaries.extend(period.accrual_end for period in first_schedule.periods)
    assert all(right > left for left, right in zip(boundaries, boundaries[1:], strict=False))
    assert boundaries[-1] == spec.maturity_date

    cashflows = generate_cashflows(spec, first_schedule)
    assert sum(row.principal_per100 for row in cashflows.rows) == spec.redemption_per100

    settlement = spec.dated_date
    compounding_frequency = spec.coupon_frequency if spec.coupon_frequency is not None else 1
    result = price_yield(
        spec,
        first_schedule,
        cashflows,
        settlement,
        yield_value,
        compounding,
        compounding_frequency,
        spec.day_count,
    )
    assert result.dirty_per100 == result.dirty_per100
    assert abs(result.dirty_per100 - (result.clean_per100 + result.accrued_per100)) <= 1e-9
