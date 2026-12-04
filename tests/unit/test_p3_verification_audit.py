"""Focused P3 verification audit tests for the six critical requirements."""

from datetime import date

import pytest

from bond_engine.errors import DomainError, ValidationError
from bond_engine.models import Compounding, CouponScheduleSpec, DateGeneration
from bond_engine.pricing.accrued import split_cashflows
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.compounding import (
    discount_factor,
    discount_factor_derivative,
    discount_factor_second_derivative,
)
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.schedule.generator import generate_coupon_schedule


def semiannual_spec(
    *, dated: date = date(2024, 1, 15), maturity: date = date(2026, 1, 15)
) -> CouponScheduleSpec:
    return CouponScheduleSpec(
        bond_id="P3-AUDIT",
        dated_date=dated,
        maturity_date=maturity,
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


@pytest.mark.parametrize(
    ("convention", "frequency", "y", "t"),
    (
        (Compounding.PERIODIC, 1, -0.005, 0.25),
        (Compounding.PERIODIC, 2, 0.05, 2.5),
        (Compounding.PERIODIC, 4, 0.12, 8.0),
        (Compounding.CONTINUOUS, None, -0.02, 0.25),
        (Compounding.CONTINUOUS, None, 0.05, 2.5),
        (Compounding.CONTINUOUS, None, 0.20, 8.0),
        (Compounding.SIMPLE, None, -0.02, 0.25),
        (Compounding.SIMPLE, None, 0.05, 2.5),
        (Compounding.SIMPLE, None, 0.20, 8.0),
    ),
)
def test_p3_derivatives_multiple_yield_time_combinations(
    convention: Compounding,
    frequency: int | None,
    y: float,
    t: float,
) -> None:
    h1 = 1e-6
    h2 = 1e-4
    plus1 = discount_factor(convention, y + h1, t, frequency)
    minus1 = discount_factor(convention, y - h1, t, frequency)
    plus2 = discount_factor(convention, y + h2, t, frequency)
    minus2 = discount_factor(convention, y - h2, t, frequency)
    center = discount_factor(convention, y, t, frequency)

    numerical_first = (plus1 - minus1) / (2 * h1)
    numerical_second = (plus2 - 2 * center + minus2) / (h2 * h2)

    assert discount_factor_derivative(convention, y, t, frequency) == pytest.approx(
        numerical_first, rel=2e-6, abs=1e-8
    )
    assert discount_factor_second_derivative(convention, y, t, frequency) == pytest.approx(
        numerical_second, rel=2e-5, abs=1e-8
    )


@pytest.mark.parametrize(
    ("yield_value", "frequency"),
    ((-2.0, 1), (-2.000001, 2), (True, 2), (0.05, True)),
)
def test_periodic_invalid_domain_raises_e_domain(yield_value, frequency) -> None:
    with pytest.raises(DomainError) as exc:
        discount_factor(Compounding.PERIODIC, yield_value, 1.0, frequency)
    assert exc.value.code == "E_DOMAIN"


@pytest.mark.parametrize(
    ("yield_value", "time"),
    ((-1.0001, 1.0), (-1.0, 2.0), (-2.0, 0.5)),
)
def test_simple_invalid_domain_raises_e_domain(yield_value: float, time: float) -> None:
    with pytest.raises(DomainError) as exc:
        discount_factor(Compounding.SIMPLE, yield_value, time)
    assert exc.value.code == "E_DOMAIN"


@pytest.mark.parametrize("frequency", [True, 0, -1, 2.0, "2", None])
def test_periodic_invalid_frequency_raises_e_domain(frequency) -> None:
    with pytest.raises(DomainError) as exc:
        discount_factor(Compounding.PERIODIC, 0.05, 1.0, frequency)
    assert exc.value.code == "E_DOMAIN"


def test_settlement_before_payment_after_and_on_payment() -> None:
    spec = semiannual_spec()
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)

    before, _ = split_cashflows(spec, schedule, cashflows, date(2025, 7, 14))
    assert [period.payment_date for period, _ in before] == [date(2025, 7, 15), date(2026, 1, 15)]

    on, _ = split_cashflows(spec, schedule, cashflows, date(2025, 7, 15))
    assert [period.payment_date for period, _ in on] == [date(2026, 1, 15)]

    after, _ = split_cashflows(spec, schedule, cashflows, date(2025, 7, 16))
    assert [period.payment_date for period, _ in after] == [date(2026, 1, 15)]


def test_settlement_before_first_coupon_includes_all_future_cashflows() -> None:
    spec = semiannual_spec(dated=date(2024, 1, 15), maturity=date(2026, 1, 15))
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)

    live, accrued = split_cashflows(spec, schedule, cashflows, date(2024, 1, 15))
    assert len(live) == len(schedule.periods)
    assert accrued == 0.0

    _, positive_accrued = split_cashflows(spec, schedule, cashflows, date(2024, 1, 30))
    assert positive_accrued > 0.0


def test_settlement_at_accrual_start_and_maturity_errors() -> None:
    spec = semiannual_spec()
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)

    _, accrued = split_cashflows(spec, schedule, cashflows, date(2024, 7, 15))
    assert accrued == 0.0

    with pytest.raises(ValidationError) as exc:
        split_cashflows(spec, schedule, cashflows, date(2026, 1, 15))
    assert exc.value.code == "E_VALIDATION"

    with pytest.raises(ValidationError) as exc:
        split_cashflows(spec, schedule, cashflows, date(2026, 1, 16))
    assert exc.value.code == "E_VALIDATION"

    with pytest.raises(ValidationError) as exc:
        split_cashflows(spec, schedule, cashflows, date(2024, 1, 14))
    assert exc.value.code == "E_VALIDATION"


@pytest.mark.parametrize(
    ("settlement", "expected_accrued"),
    (
        (date(2024, 1, 15), 0.0),
        (date(2024, 1, 16), (100.0 * 0.08 / 2.0) * (1.0 / 182.0)),
        (date(2024, 7, 15), 0.0),
        (date(2024, 7, 16), (100.0 * 0.08 / 2.0) * (1.0 / 184.0)),
    ),
)
def test_accrued_interest_independent_numeric_values(
    settlement: date,
    expected_accrued: float,
) -> None:
    spec = semiannual_spec()
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)

    _, accrued = split_cashflows(spec, schedule, cashflows, settlement)
    assert accrued == pytest.approx(expected_accrued, abs=1e-10)


def test_holiday_shift_full_period_accrued_and_live_filter() -> None:
    spec = CouponScheduleSpec(
        bond_id="P3-HOLIDAY-FULL",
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

    live, accrued = split_cashflows(spec, schedule, cashflows, date(2026, 1, 26))
    assert len(live) == 1
    period, _ = live[0]
    assert period.accrual_end == date(2026, 1, 26)
    assert period.payment_date == date(2026, 1, 27)

    period_days = (period.accrual_end - period.accrual_start).days
    elapsed_days = (date(2026, 1, 26) - period.accrual_start).days
    independent_accrued = (100.0 * 0.08 / 2.0) * elapsed_days / period_days
    assert accrued == pytest.approx(independent_accrued, abs=1e-12)
    assert accrued >= 0.0


def test_three_yields_monotonic_and_trace_clean_relationship() -> None:
    spec = CouponScheduleSpec(
        bond_id="P3-MONO",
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

    yields = (0.05, 0.10, 0.15)
    dirty = []
    for y in yields:
        result = price_yield(
            spec,
            schedule,
            cashflows,
            date(2026, 1, 15),
            y,
            Compounding.PERIODIC,
            1,
            "ACT_ACT_ICMA",
            trace=True,
        )
        assert abs(result.clean_per100 - (result.dirty_per100 - result.accrued_per100)) <= 1e-12
        assert abs(result.dirty_amount - result.dirty_per100 * spec.face_value / 100) <= 1e-12
        dirty.append(result.dirty_per100)

    assert dirty[0] > dirty[1] > dirty[2]


def test_trace_excludes_settled_cashflows() -> None:
    spec = semiannual_spec()
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)

    result = price_yield(
        spec,
        schedule,
        cashflows,
        date(2025, 7, 16),
        0.08,
        Compounding.PERIODIC,
        2,
        "ACT_ACT_ICMA",
        trace=True,
    )

    assert len(result.cash_flow_trace) == 1
    assert result.cash_flow_trace[0].payment_date == date(2026, 1, 15)


def test_face_value_scaling_and_per100_invariance() -> None:
    def price(face: float):
        spec = CouponScheduleSpec(
            bond_id="P3-FACE",
            dated_date=date(2026, 1, 15),
            maturity_date=date(2029, 1, 15),
            coupon_frequency=1,
            coupon_rate=0.08,
            face_value=face,
            redemption_per100=100.0,
            day_count="ACT_ACT_ICMA",
            business_day_convention="UNADJUSTED",
            calendar_id="WEEKENDS_ONLY",
            eom=False,
            date_generation=DateGeneration.BACKWARD,
        )
        schedule = generate_coupon_schedule(spec)
        cashflows = generate_cashflows(spec, schedule)
        return price_yield(
            spec,
            schedule,
            cashflows,
            date(2026, 1, 15),
            0.10,
            Compounding.PERIODIC,
            1,
            "ACT_ACT_ICMA",
        )

    low = price(100.0)
    medium = price(1000.0)
    high = price(7500.0)

    assert low.dirty_per100 == pytest.approx(medium.dirty_per100, abs=1e-12)
    assert medium.dirty_per100 == pytest.approx(high.dirty_per100, abs=1e-12)
    assert medium.dirty_amount == pytest.approx(low.dirty_amount * 10.0, abs=1e-9)
    assert high.dirty_amount == pytest.approx(low.dirty_amount * 75.0, abs=1e-9)


def test_trace_recomputed_independently_for_regular_and_stub() -> None:
    spec = CouponScheduleSpec(
        bond_id="P3-TRACE",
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
        trace=True,
    )

    assert len(result.cash_flow_trace) == len(schedule.periods)
    trace_dates = [row.payment_date for row in result.cash_flow_trace]
    assert trace_dates == sorted(trace_dates)

    trace_total = 0.0
    for row in result.cash_flow_trace:
        independent_time = (row.payment_date - settlement).days / 365.0
        independent_df = (1.0 + 0.07 / 2.0) ** (-2.0 * independent_time)
        independent_pv = row.total_per100 * independent_df
        assert row.discount_time == pytest.approx(independent_time, abs=1e-12)
        assert row.discount_factor == pytest.approx(independent_df, rel=1e-12, abs=1e-12)
        assert row.present_value_per100 == pytest.approx(independent_pv, rel=1e-12, abs=1e-12)
        trace_total += row.present_value_per100

    assert abs(result.dirty_per100 - trace_total) <= 1e-12
