"""P4 QuantLib reference construction tests."""

from datetime import date

from bond_engine.models import Compounding, CouponScheduleSpec, DateGeneration
from bond_engine.validation.generator import GeneratedBond
from bond_engine.validation.quantlib_ref import compare_schedule, reference_pricing


def test_p4_quantlib_fixed_rate_golden() -> None:
    spec = CouponScheduleSpec(
        bond_id="P4-GOLD",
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
    record = GeneratedBond(
        bond_id="P4-GOLD",
        spec=spec,
        settlement_date=date(2026, 1, 15),
        yield_value=0.10,
        compounding=Compounding.PERIODIC,
        compounding_frequency=1,
        discount_day_count="ACT_ACT_ICMA",
        seed=42,
    )

    schedule = compare_schedule(record)
    assert schedule.matches

    reference = reference_pricing(record)
    assert hasattr(reference, "clean_per100")
    assert abs(reference.clean_per100 - 95.02629601803156) < 1e-8
