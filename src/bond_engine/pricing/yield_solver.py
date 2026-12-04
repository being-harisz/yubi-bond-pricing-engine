"""P5 safeguarded-Newton yield-to-market-price solver for Mode A."""

from __future__ import annotations

import math
from datetime import date

from bond_engine.conventions.day_count import SUPPORTED_DAY_COUNTS
from bond_engine.errors import (
    DomainError,
    SolverNoBracketError,
    SolverNoConvergenceError,
    UnsupportedConventionError,
    ValidationError,
)
from bond_engine.models import (
    Compounding,
    CouponCashFlowSchedule,
    CouponSchedule,
    CouponScheduleSpec,
    YieldSolverResult,
)
from bond_engine.pricing.accrued import split_cashflows
from bond_engine.pricing.compounding import discount_factor_derivative
from bond_engine.pricing.yield_pricer import price_yield


def _normalise_convention(compounding: Compounding | str) -> Compounding:
    try:
        return compounding if isinstance(compounding, Compounding) else Compounding(compounding)
    except ValueError as exc:
        raise UnsupportedConventionError("compounding", str(compounding)) from exc


def solve_ytm(
    spec: CouponScheduleSpec,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    settlement_date: date,
    market_price: float,
    price_kind: str = "CLEAN",
    compounding: Compounding | str = Compounding.PERIODIC,
    frequency: int | None = None,
    discount_day_count: str | None = None,
    *,
    initial_guess: float | None = None,
    tolerance: float = 1e-12,
    max_iterations: int = 100,
) -> YieldSolverResult:
    """Solve the annual Mode-A yield that reprices a clean or dirty market price.

    The input market price is per 100 face.  Clean prices are converted to the
    target dirty price using the engine's existing accrued-interest routine.
    """
    if not isinstance(market_price, (int, float)) or isinstance(market_price, bool):
        raise ValidationError("market_price", "market price must be a real number")
    market_price_value = float(market_price)
    if not math.isfinite(market_price_value):
        raise ValidationError("market_price", "market price must be finite")

    kind = str(price_kind).upper()
    if kind not in ("CLEAN", "DIRTY"):
        raise ValidationError("price_kind", "price kind must be CLEAN or DIRTY")
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValidationError("tolerance", "solver tolerance must be positive and finite")
    if (
        isinstance(max_iterations, bool)
        or not isinstance(max_iterations, int)
        or max_iterations <= 0
    ):
        raise ValidationError("max_iterations", "maximum iterations must be positive")

    convention = _normalise_convention(compounding)
    dc = discount_day_count or spec.day_count
    if dc not in SUPPORTED_DAY_COUNTS:
        raise UnsupportedConventionError("discount_day_count", dc)

    if convention == Compounding.PERIODIC:
        if frequency is None:
            frequency = spec.coupon_frequency or 1
        if isinstance(frequency, bool) or not isinstance(frequency, int) or frequency <= 0:
            raise ValidationError("frequency", "periodic compounding requires a positive frequency")
    elif frequency is not None and (
        isinstance(frequency, bool) or not isinstance(frequency, int) or frequency <= 0
    ):
        raise ValidationError("frequency", "yield frequency must be a positive integer")

    _, accrued = split_cashflows(spec, schedule, cashflows, settlement_date)
    target_dirty = market_price_value + accrued if kind == "CLEAN" else market_price_value
    if not math.isfinite(target_dirty):
        raise DomainError("target_dirty", "target dirty price must be finite")

    def reprice(y: float, *, trace: bool = False):
        return price_yield(
            spec,
            schedule,
            cashflows,
            settlement_date,
            y,
            convention,
            frequency,
            dc,
            trace=trace,
        )

    def residual(y: float) -> float:
        return reprice(y).dirty_per100 - target_dirty

    if convention == Compounding.PERIODIC:
        y_low = max(-0.5, -float(frequency) + 1e-6)
    else:
        y_low = -0.5
    if convention == Compounding.SIMPLE:
        reference_pricer = reprice(0.0, trace=True)
        longest_time = max(
            (row.discount_time for row in reference_pricer.cash_flow_trace),
            default=1.0,
        )
        simple_lower = -1.0 / longest_time + 1e-8
        y_low = max(y_low, simple_lower)
    y_high = 5.0

    f_low = residual(y_low)
    f_high = residual(y_high)
    if not (f_low >= 0.0 and f_high <= 0.0):
        raise SolverNoBracketError(
            f"target dirty price {target_dirty:.16g} is not bracketed by "
            f"[{y_low:.16g}, {y_high:.16g}]"
        )

    if initial_guess is None:
        y_guess = spec.coupon_rate if spec.coupon_rate != 0 else 0.05
    else:
        if not isinstance(initial_guess, (int, float)) or isinstance(initial_guess, bool):
            raise ValidationError("initial_guess", "initial guess must be a real number")
        y_guess = float(initial_guess)
        if not math.isfinite(y_guess):
            raise ValidationError("initial_guess", "initial guess must be finite")
    y_guess = min(y_high, max(y_low, y_guess))

    y = y_guess
    f = residual(y)
    converged = abs(f) <= tolerance * max(1.0, abs(target_dirty))
    iterations = 0

    while not converged and iterations < max_iterations:
        iterations += 1
        traced = reprice(y, trace=True)

        derivative = 0.0
        derivative_terms: list[float] = []
        for row in traced.cash_flow_trace:
            derivative_terms.append(
                row.total_per100
                * discount_factor_derivative(
                    convention,
                    y,
                    row.discount_time,
                    frequency,
                )
            )
        derivative = math.fsum(derivative_terms)

        newton = (
            y - f / derivative
            if math.isfinite(derivative) and abs(derivative) > 1e-14
            else math.nan
        )
        if not math.isfinite(newton) or newton <= y_low or newton >= y_high:
            newton = (y_low + y_high) / 2.0

        y_new = newton
        f_new = residual(y_new)

        if f_new == 0.0:
            y_low = y_high = y_new
        elif f_new > 0.0:
            y_low = y_new
        else:
            y_high = y_new

        if abs(f_new) <= tolerance * max(1.0, abs(target_dirty)) or abs(y_new - y) <= 1e-14:
            y = y_new
            f = f_new
            converged = True
            break

        y = y_new
        f = f_new

    if not converged:
        raise SolverNoConvergenceError(
            f"yield solver did not converge in {max_iterations} iterations "
            f"(last repricing error={f:.16g})"
        )

    repriced = reprice(y)
    repricing_error = repriced.dirty_per100 - target_dirty
    if not math.isfinite(repricing_error) or abs(repricing_error) > tolerance * max(
        1.0, abs(target_dirty)
    ):
        raise SolverNoConvergenceError(
            f"yield solution failed repricing check; error={repricing_error:.16g}"
        )

    return YieldSolverResult(
        bond_id=spec.bond_id,
        yield_value=y,
        compounding=convention,
        frequency=frequency,
        discount_day_count=dc,
        settlement_date=settlement_date,
        market_price_per100=market_price_value,
        market_price_kind=kind,
        target_dirty_per100=target_dirty,
        repricing_error_per100=repricing_error,
        iterations=iterations,
        converged=True,
    )
