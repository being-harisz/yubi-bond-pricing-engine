"""P8 elasticity and scenario analysis built on P3/P5/P6 pricing."""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import date, timedelta

from bond_engine.errors import ValidationError
from bond_engine.models import (
    Compounding,
    CouponCashFlowSchedule,
    CouponSchedule,
    CouponScheduleSpec,
    CouponSensitivityResult,
    CurveScenarioResult,
    ElasticityResult,
    MaturitySensitivityResult,
    YieldSensitivityResult,
)
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.curve import ZeroCurve
from bond_engine.pricing.curve_pricer import price_bond_with_curve
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.risk.curve_risk import calculate_curve_risk
from bond_engine.risk.yield_risk import calculate_analytic_risk
from bond_engine.schedule.generator import generate_coupon_schedule


def _percentage_change(base: float, scenario: float) -> float:
    if abs(base) <= 1e-15:
        raise ValidationError("base_price", "percentage change requires a non-zero base price")
    return (scenario - base) / base * 100.0


def analyze_yield_sensitivity(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    base_yield: float,
    shocks: Iterable[float] | None = None,
    compounding: Compounding | str = Compounding.PERIODIC,
    frequency: int | None = None,
    discount_day_count: str | None = None,
    *,
    yield_shocks: Iterable[float] | None = None,
    yield_shocks_bp: Iterable[float] | None = None,
    shocks_bp: Iterable[float] | None = None,
    shock_unit: str = "DECIMAL",
) -> tuple[YieldSensitivityResult, ...]:
    """Reprice independent absolute or bp yield shocks.

    Shock units are decimal yields by default. ``shock_unit="BP"`` converts each
    value with 1 bp = 0.0001. Approximation uses dirty P, modified duration and
    convexity from P5; no original schedule or spec is mutated.
    """
    values = yield_shocks_bp or shocks_bp
    if values is None:
        values = yield_shocks if yield_shocks is not None else shocks
    if yield_shocks_bp is not None or shocks_bp is not None:
        unit = "BP"
    else:
        unit = shock_unit.upper()
    if values is None:
        raise ValidationError("yield_shocks", "at least one yield shock is required")
    try:
        convention = (
            compounding if isinstance(compounding, Compounding) else Compounding(compounding)
        )
    except ValueError as exc:
        raise ValidationError("compounding", f"unsupported compounding: {compounding}") from exc

    if unit not in ("DECIMAL", "BP"):
        raise ValidationError("shock_unit", "shock_unit must be DECIMAL or BP")
    dc = discount_day_count or spec.day_count
    effective_frequency = frequency
    if convention == Compounding.PERIODIC and effective_frequency is None:
        effective_frequency = spec.coupon_frequency or 1
    if not math.isfinite(float(base_yield)):
        raise ValidationError("base_yield", "base yield must be finite")

    base = price_yield(
        spec,
        schedule,
        cashflows,
        settlement_date,
        float(base_yield),
        convention,
        effective_frequency,
        dc,
    )
    risk = calculate_analytic_risk(
        spec,
        schedule,
        cashflows,
        settlement_date,
        float(base_yield),
        convention,
        effective_frequency,
        dc,
    )

    results: list[YieldSensitivityResult] = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValidationError("yield_shock", "yield shock must be real")
        supplied = float(value)
        if not math.isfinite(supplied):
            raise ValidationError("yield_shock", "yield shock must be finite")
        shock_decimal = supplied * 1e-4 if unit == "BP" else supplied
        shocked_yield = float(base_yield) + shock_decimal
        scenario = price_yield(
            spec,
            schedule,
            cashflows,
            settlement_date,
            shocked_yield,
            convention,
            effective_frequency,
            dc,
        )
        actual_change = scenario.dirty_per100 - base.dirty_per100
        duration_change = -base.dirty_per100 * risk.modified_duration * shock_decimal
        convexity_change = (
            -base.dirty_per100 * risk.modified_duration * shock_decimal
            + 0.5 * base.dirty_per100 * risk.convexity * shock_decimal * shock_decimal
        )
        results.append(
            YieldSensitivityResult(
                shock_decimal=shock_decimal,
                shock_bp=shock_decimal / 1e-4,
                shocked_yield=shocked_yield,
                clean_per100=scenario.clean_per100,
                dirty_per100=scenario.dirty_per100,
                clean_amount=scenario.clean_amount,
                dirty_amount=scenario.dirty_amount,
                price_change_per100=actual_change,
                price_change_percent=_percentage_change(base.dirty_per100, scenario.dirty_per100),
                duration_approx_per100=duration_change,
                convexity_approx_per100=convexity_change,
                duration_error_per100=duration_change - actual_change,
                convexity_error_per100=convexity_change - actual_change,
            )
        )
    return tuple(results)


def analyze_coupon_sensitivity(
    spec: CouponScheduleSpec,
    settlement_date: date,
    base_coupon: float,
    coupon_shocks: Iterable[float] | None = None,
    *,
    coupon_rates: Iterable[float] | None = None,
    coupon_changes: Iterable[float] | None = None,
    coupon_shocks_bp: Iterable[float] | None = None,
    shock_unit: str = "DECIMAL",
    frequency: int | None = None,
    base_yield: float = 0.08,
    compounding: Compounding | str = Compounding.PERIODIC,
) -> tuple[CouponSensitivityResult, ...]:
    """Rebuild schedules and cashflows for independent coupon scenarios."""
    if coupon_rates is not None:
        scenarios = tuple(coupon_rates)
        absolute_changes = True
    elif coupon_shocks_bp is not None:
        scenarios = tuple(base_coupon + float(value) * 1e-4 for value in coupon_shocks_bp)
        absolute_changes = True
    elif coupon_changes is not None:
        scenarios = tuple(base_coupon + float(value) for value in coupon_changes)
        absolute_changes = True
    else:
        if coupon_shocks is None:
            raise ValidationError("coupon_shocks", "coupon scenarios are required")
        unit = shock_unit.upper()
        if unit not in ("DECIMAL", "BP"):
            raise ValidationError("shock_unit", "shock_unit must be DECIMAL or BP")
        scenarios = tuple(
            base_coupon + (float(value) * 1e-4 if unit == "BP" else float(value))
            for value in coupon_shocks
        )
        absolute_changes = True

    try:
        convention = (
            compounding if isinstance(compounding, Compounding) else Compounding(compounding)
        )
    except ValueError as exc:
        raise ValidationError("compounding", f"unsupported compounding: {compounding}") from exc
    if not math.isfinite(float(base_yield)):
        raise ValidationError("base_yield", "base yield must be finite")

    base_schedule = generate_coupon_schedule(spec)
    base_cashflows = generate_cashflows(spec, base_schedule)
    base = price_yield(
        spec,
        base_schedule,
        base_cashflows,
        settlement_date,
        float(base_yield),
        convention,
        spec.coupon_frequency or 1,
        spec.day_count,
    )
    del absolute_changes

    results: list[CouponSensitivityResult] = []
    for coupon_rate in scenarios:
        coupon = float(coupon_rate)
        if not math.isfinite(coupon) or coupon < 0:
            raise ValidationError("coupon_rate", "coupon rate must be finite and non-negative")
        scenario_frequency = frequency
        if coupon == 0:
            scenario_frequency = None
        elif scenario_frequency is None:
            scenario_frequency = spec.coupon_frequency
        if coupon > 0 and scenario_frequency not in (1, 2, 4, 12):
            raise ValidationError("coupon_frequency", "coupon frequency must be 1, 2, 4 or 12")

        scenario_spec = spec.model_copy(
            update={
                "coupon_rate": coupon,
                "coupon_frequency": scenario_frequency,
            }
        )
        scenario_schedule = generate_coupon_schedule(scenario_spec)
        scenario_cashflows = generate_cashflows(scenario_spec, scenario_schedule)
        scenario = price_yield(
            scenario_spec,
            scenario_schedule,
            scenario_cashflows,
            settlement_date,
            float(base_yield),
            convention,
            scenario_frequency or 1,
            spec.day_count,
        )
        change = scenario.dirty_per100 - base.dirty_per100
        results.append(
            CouponSensitivityResult(
                coupon_rate=coupon,
                coupon_frequency=scenario_frequency,
                clean_per100=scenario.clean_per100,
                dirty_per100=scenario.dirty_per100,
                price_change_per100=change,
                price_change_percent=_percentage_change(base.dirty_per100, scenario.dirty_per100),
                coupon_change_decimal=coupon - base_coupon,
            )
        )
    return tuple(results)


def analyze_maturity_sensitivity(
    spec: CouponScheduleSpec,
    settlement_date: date,
    maturity_changes: Iterable[int | timedelta | date] | None = None,
    base_yield: float = 0.08,
    compounding: Compounding | str = Compounding.PERIODIC,
    frequency: int | None = None,
    *,
    maturity_dates: Iterable[date] | None = None,
    maturity_days: Iterable[int] | None = None,
) -> tuple[MaturitySensitivityResult, ...]:
    """Rebuild schedules for independent maturity-date or day changes."""
    if maturity_dates is not None:
        changes = tuple(maturity_dates)
    elif maturity_days is not None:
        changes = tuple(maturity_days)
    elif maturity_changes is not None:
        changes = tuple(maturity_changes)
    else:
        raise ValidationError("maturity_changes", "maturity scenarios are required")

    try:
        convention = (
            compounding if isinstance(compounding, Compounding) else Compounding(compounding)
        )
    except ValueError as exc:
        raise ValidationError("compounding", f"unsupported compounding: {compounding}") from exc

    base_schedule = generate_coupon_schedule(spec)
    base_cashflows = generate_cashflows(spec, base_schedule)
    effective_frequency = frequency
    if convention == Compounding.PERIODIC and effective_frequency is None:
        effective_frequency = spec.coupon_frequency or 1

    base = price_yield(
        spec,
        base_schedule,
        base_cashflows,
        settlement_date,
        base_yield,
        convention,
        effective_frequency,
        spec.day_count,
    )
    results: list[MaturitySensitivityResult] = []
    for change in changes:
        if isinstance(change, date):
            new_maturity = change
            change_days = (new_maturity - spec.maturity_date).days
        elif isinstance(change, timedelta):
            change_days = change.days
            new_maturity = spec.maturity_date + change
        elif isinstance(change, int) and not isinstance(change, bool):
            change_days = change
            new_maturity = spec.maturity_date + timedelta(days=change)
        else:
            raise ValidationError("maturity_change", "maturity change must be days or a date")
        if new_maturity <= spec.dated_date:
            raise ValidationError("maturity_date", "scenario maturity must follow dated date")
        if new_maturity <= settlement_date:
            raise ValidationError("maturity_date", "scenario maturity must follow settlement")

        scenario_spec = spec.model_copy(update={"maturity_date": new_maturity})
        scenario_schedule = generate_coupon_schedule(scenario_spec)
        scenario_cashflows = generate_cashflows(scenario_spec, scenario_schedule)
        scenario = price_yield(
            scenario_spec,
            scenario_schedule,
            scenario_cashflows,
            settlement_date,
            base_yield,
            convention,
            effective_frequency,
            spec.day_count,
        )
        change_per100 = scenario.dirty_per100 - base.dirty_per100
        results.append(
            MaturitySensitivityResult(
                maturity_date=new_maturity,
                maturity_change_days=change_days,
                clean_per100=scenario.clean_per100,
                dirty_per100=scenario.dirty_per100,
                price_change_per100=change_per100,
                price_change_percent=_percentage_change(base.dirty_per100, scenario.dirty_per100),
            )
        )
    return tuple(results)


def analyze_curve_scenarios(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    curve: ZeroCurve,
    curve_shifts: Iterable[float] | None = None,
    *,
    shocks_bp: Iterable[float] | None = None,
    shifts_bp: Iterable[float] | None = None,
) -> tuple[CurveScenarioResult, ...]:
    """Reprice independent ±parallel shifted curves."""
    bp_values = shocks_bp if shocks_bp is not None else shifts_bp
    values = bp_values if bp_values is not None else curve_shifts
    if values is None:
        raise ValidationError("curve_shifts", "curve scenarios are required")
    bp_mode = bp_values is not None

    base = price_bond_with_curve(spec, schedule, cashflows, settlement_date, curve)
    risk = calculate_curve_risk(spec, schedule, cashflows, settlement_date, curve)

    results: list[CurveScenarioResult] = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValidationError("curve_shift", "curve shift must be real")
        supplied = float(value)
        if not math.isfinite(supplied):
            raise ValidationError("curve_shift", "curve shift must be finite")
        shock_decimal = supplied * 1e-4 if bp_mode else supplied
        shifted = curve.shifted(shock_decimal)
        scenario = price_bond_with_curve(spec, schedule, cashflows, settlement_date, shifted)
        actual_change = scenario.dirty_per100 - base.dirty_per100
        duration_change = -base.dirty_per100 * risk.effective_duration * shock_decimal
        convexity_change = (
            -base.dirty_per100 * risk.effective_duration * shock_decimal
            + 0.5 * base.dirty_per100 * risk.convexity * shock_decimal * shock_decimal
        )
        results.append(
            CurveScenarioResult(
                shock_decimal=shock_decimal,
                shock_bp=shock_decimal / 1e-4,
                clean_per100=scenario.clean_per100,
                dirty_per100=scenario.dirty_per100,
                clean_amount=scenario.clean_amount,
                dirty_amount=scenario.dirty_amount,
                price_change_per100=actual_change,
                price_change_percent=_percentage_change(base.dirty_per100, scenario.dirty_per100),
                duration_approx_per100=duration_change,
                convexity_approx_per100=convexity_change,
                duration_error_per100=duration_change - actual_change,
                convexity_error_per100=convexity_change - actual_change,
            )
        )
    return tuple(results)


def calculate_scenario_elasticity(
    base_price: float,
    shocked_price: float,
    base_value: float,
    shocked_value: float,
) -> float:
    """Finite-difference elasticity with safe near-zero denominator handling."""
    price_denominator = abs(base_price) > 1e-15
    value_denominator = abs(shocked_value - base_value) > 1e-15
    if not price_denominator or not value_denominator:
        return 0.0
    return (
        ((shocked_price - base_price) / base_price) / ((shocked_value - base_value) / base_value)
        if abs(base_value) > 1e-15
        else 0.0
    )


def calculate_yield_price_elasticity(
    base_price: float,
    shocked_price: float,
    base_yield: float,
    shocked_yield: float,
) -> float:
    """Return (dP/dy)(y/P) as a finite-difference percentage elasticity."""
    return calculate_scenario_elasticity(
        base_price,
        shocked_price,
        base_yield,
        shocked_yield,
    )


def calculate_coupon_price_elasticity(
    base_price: float,
    shocked_price: float,
    base_coupon: float,
    shocked_coupon: float,
) -> float | None:
    """Return coupon-price elasticity, or None for a zero coupon denominator."""
    if abs(base_coupon) <= 1e-15:
        return None
    return calculate_scenario_elasticity(
        base_price,
        shocked_price,
        base_coupon,
        shocked_coupon,
    )


def analyze_elasticities(
    base_price: float,
    shocked_price: float,
    base_yield: float,
    shocked_yield: float,
    base_coupon: float | None = None,
    shocked_coupon: float | None = None,
) -> ElasticityResult:
    """Return separate yield-price and coupon-price elasticity metrics."""
    coupon_elasticity = None
    if base_coupon is not None and shocked_coupon is not None:
        coupon_elasticity = calculate_coupon_price_elasticity(
            base_price,
            shocked_price,
            base_coupon,
            shocked_coupon,
        )
    return ElasticityResult(
        yield_price_elasticity=calculate_yield_price_elasticity(
            base_price,
            shocked_price,
            base_yield,
            shocked_yield,
        ),
        coupon_price_elasticity=coupon_elasticity,
    )
