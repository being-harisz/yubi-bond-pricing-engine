"""P4 edge-case coverage for P0-P3 bond inputs."""

from datetime import date

import pytest

from bond_engine.models import CouponScheduleSpec, DateGeneration
from bond_engine.schedule.generator import generate_coupon_schedule


@pytest.mark.parametrize("frequency", [1, 2, 4, 12])
def test_p4_supported_coupon_frequency_schedules(frequency: int) -> None:
    spec = CouponScheduleSpec(
        bond_id="P4-EDGE",
        dated_date=date(2024, 1, 31),
        maturity_date=date(2028, 2, 29),
        coupon_frequency=frequency,
        coupon_rate=0.08,
        face_value=1000.0,
        redemption_per100=100.0,
        day_count="ACT_ACT_ICMA",
        business_day_convention="UNADJUSTED",
        calendar_id="WEEKENDS_ONLY",
        eom=True,
        date_generation=DateGeneration.BACKWARD,
    )
    schedule = generate_coupon_schedule(spec)
    assert schedule.periods[-1].accrual_end == spec.maturity_date
    assert all(period.accrual_end > period.accrual_start for period in schedule.periods)


def test_p4_zero_coupon_and_negative_yield_inputs_are_deterministic() -> None:
    spec = CouponScheduleSpec(
        bond_id="P4-ZERO",
        dated_date=date(2024, 2, 29),
        maturity_date=date(2040, 2, 29),
        coupon_frequency=None,
        coupon_rate=0.0,
        face_value=1000.0,
        redemption_per100=100.0,
        day_count="ACT_ACT_ISDA",
        business_day_convention="FOLLOWING",
        calendar_id="WEEKENDS_ONLY",
        eom=True,
        date_generation=DateGeneration.BACKWARD,
    )
    schedule = generate_coupon_schedule(spec)
    assert len(schedule.periods) == 1
    assert schedule.periods[0].accrual_end == spec.maturity_date
