"""P5 analytic risk measures for yield-based Mode A bonds."""

from __future__ import annotations

import math
from datetime import date

from bond_engine.models import (
    Compounding,
    CouponCashFlowSchedule,
    CouponSchedule,
    CouponScheduleSpec,
    DV01Result,
    RiskResult,
)
from bond_engine.pricing.compounding import (
    discount_factor_derivative,
    discount_factor_second_derivative,
)
from bond_engine.pricing.yield_pricer import price_yield


def _analytic_components(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    yield_value: float,
    compounding: Compounding | str,
    frequency: int | None,
    discount_day_count: str,
) -> tuple[float, float, float, float]:
    """Return dirty price, first derivative, second derivative and Macaulay numerator."""
    convention = compounding if isinstance(compounding, Compounding) else Compounding(compounding)
    effective_frequency = frequency
    if convention == Compounding.PERIODIC and effective_frequency is None:
        effective_frequency = spec.coupon_frequency or 1

    result = price_yield(
        spec,
        schedule,
        cashflows,
        settlement_date,
        yield_value,
        convention,
        effective_frequency,
        discount_day_count,
        trace=True,
    )
    first_terms: list[float] = []
    second_terms: list[float] = []
    macaulay_terms: list[float] = []
    for row in result.cash_flow_trace:
        first_terms.append(
            row.total_per100
            * discount_factor_derivative(
                convention, yield_value, row.discount_time, effective_frequency
            )
        )
        second_terms.append(
            row.total_per100
            * discount_factor_second_derivative(
                convention, yield_value, row.discount_time, effective_frequency
            )
        )
        macaulay_terms.append(row.discount_time * row.present_value_per100)

    first_derivative = math.fsum(first_terms)
    second_derivative = math.fsum(second_terms)
    macaulay_numerator = math.fsum(macaulay_terms)
    return result.dirty_per100, first_derivative, second_derivative, macaulay_numerator


def calculate_macaulay_duration(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    yield_value: float,
    compounding: Compounding | str,
    frequency: int | None,
    discount_day_count: str,
) -> float:
    """Return Macaulay duration in years, weighted by live cash-flow present values."""
    price, _, _, numerator = _analytic_components(
        spec,
        schedule,
        cashflows,
        settlement_date,
        yield_value,
        compounding,
        frequency,
        discount_day_count,
    )
    return numerator / price


def calculate_modified_duration(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    yield_value: float,
    compounding: Compounding | str,
    frequency: int | None,
    discount_day_count: str,
) -> float:
    """Return modified duration: ``-dP/dy / P`` in years."""
    price, first_derivative, _, _ = _analytic_components(
        spec,
        schedule,
        cashflows,
        settlement_date,
        yield_value,
        compounding,
        frequency,
        discount_day_count,
    )
    return -first_derivative / price


def calculate_convexity(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    yield_value: float,
    compounding: Compounding | str,
    frequency: int | None,
    discount_day_count: str,
) -> float:
    """Return yield convexity as ``d2P/dy2 / P``."""
    price, _, second_derivative, _ = _analytic_components(
        spec,
        schedule,
        cashflows,
        settlement_date,
        yield_value,
        compounding,
        frequency,
        discount_day_count,
    )
    return second_derivative / price


def calculate_dv01(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    yield_value: float,
    compounding: Compounding | str,
    frequency: int | None,
    discount_day_count: str,
) -> DV01Result:
    """Return DV01 per 100 face and scaled to the bond's actual face value."""
    price, first_derivative, _, _ = _analytic_components(
        spec,
        schedule,
        cashflows,
        settlement_date,
        yield_value,
        compounding,
        frequency,
        discount_day_count,
    )
    dv01_per100 = -first_derivative * 1e-4
    dv01_amount = dv01_per100 * spec.face_value / 100.0
    return DV01Result(dv01_per100=dv01_per100, dv01_amount=dv01_amount)


def calculate_analytic_risk(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    yield_value: float,
    compounding: Compounding | str,
    frequency: int | None,
    discount_day_count: str,
) -> RiskResult:
    """Return all analytic yield risk measures with consistent per-100 scaling."""
    macaulay = calculate_macaulay_duration(
        spec,
        schedule,
        cashflows,
        settlement_date,
        yield_value,
        compounding,
        frequency,
        discount_day_count,
    )
    modified = calculate_modified_duration(
        spec,
        schedule,
        cashflows,
        settlement_date,
        yield_value,
        compounding,
        frequency,
        discount_day_count,
    )
    convexity = calculate_convexity(
        spec,
        schedule,
        cashflows,
        settlement_date,
        yield_value,
        compounding,
        frequency,
        discount_day_count,
    )
    dv01 = calculate_dv01(
        spec,
        schedule,
        cashflows,
        settlement_date,
        yield_value,
        compounding,
        frequency,
        discount_day_count,
    )
    return RiskResult(
        macaulay_duration=macaulay,
        modified_duration=modified,
        convexity=convexity,
        dv01_per100=dv01.dv01_per100,
        dv01_amount=dv01.dv01_amount,
    )
