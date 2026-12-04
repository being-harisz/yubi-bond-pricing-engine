"""Float64 discount factors and derivatives for P3 yield compounding."""

from __future__ import annotations

import math

from bond_engine.errors import DomainError, UnsupportedConventionError
from bond_engine.models import Compounding


def _validate_time(t: float) -> float:
    if not isinstance(t, (int, float)) or isinstance(t, bool):
        raise DomainError("discount_time", "time t must be a real number")
    value = float(t)
    if not math.isfinite(value) or value < 0:
        raise DomainError("discount_time", "discount time must be finite and non-negative")
    return value


def _validate_yield(y: float) -> float:
    if not isinstance(y, (int, float)) or isinstance(y, bool):
        raise DomainError("yield", "yield y must be a real number")
    value = float(y)
    if not math.isfinite(value):
        raise DomainError("yield", "yield must be finite")
    return value


def discount_factor(
    convention: Compounding | str,
    y: float,
    t: float,
    frequency: int | None = None,
) -> float:
    """Return a float64 discount factor for y in decimal annual yield and t in years."""
    try:
        compounding = convention if isinstance(convention, Compounding) else Compounding(convention)
    except ValueError as exc:
        raise UnsupportedConventionError("compounding", str(convention)) from exc

    yield_value = _validate_yield(y)
    time = _validate_time(t)

    if compounding == Compounding.PERIODIC:
        if (
            frequency is None
            or isinstance(frequency, bool)
            or not isinstance(frequency, int)
            or frequency <= 0
        ):
            raise DomainError("frequency", "periodic compounding requires a positive frequency")
        base = 1.0 + yield_value / float(frequency)
        if base <= 0:
            raise DomainError("yield", "1 + y/m must be greater than zero")
        value = base ** (-float(frequency) * time)
    elif compounding == Compounding.CONTINUOUS:
        value = math.exp(-yield_value * time)
    else:
        base = 1.0 + yield_value * time
        if base <= 0:
            raise DomainError("yield", "1 + y*t must be greater than zero")
        value = 1.0 / base

    if not math.isfinite(value) or value <= 0:
        raise DomainError("discount_factor", "discount factor must be finite and positive")
    return value


def discount_factor_derivative(
    convention: Compounding | str,
    y: float,
    t: float,
    frequency: int | None = None,
) -> float:
    """Return the first derivative dDF/dy for yield y and time t in years."""
    try:
        compounding = convention if isinstance(convention, Compounding) else Compounding(convention)
    except ValueError as exc:
        raise UnsupportedConventionError("compounding", str(convention)) from exc

    yield_value = _validate_yield(y)
    time = _validate_time(t)
    factor = discount_factor(compounding, yield_value, time, frequency)

    if compounding == Compounding.PERIODIC:
        if (
            frequency is None
            or isinstance(frequency, bool)
            or not isinstance(frequency, int)
            or frequency <= 0
        ):
            raise DomainError("frequency", "periodic compounding requires a positive frequency")
        base = 1.0 + yield_value / float(frequency)
        if base <= 0:
            raise DomainError("yield", "1 + y/m must be greater than zero")
        return -time * base ** (-float(frequency) * time - 1.0)
    if compounding == Compounding.CONTINUOUS:
        return -time * factor

    base = 1.0 + yield_value * time
    if base <= 0:
        raise DomainError("yield", "1 + y*t must be greater than zero")
    return -time * factor * factor


def discount_factor_second_derivative(
    convention: Compounding | str,
    y: float,
    t: float,
    frequency: int | None = None,
) -> float:
    """Return the second derivative d2DF/dy2 for yield y and time t in years."""
    try:
        compounding = convention if isinstance(convention, Compounding) else Compounding(convention)
    except ValueError as exc:
        raise UnsupportedConventionError("compounding", str(convention)) from exc

    yield_value = _validate_yield(y)
    time = _validate_time(t)
    factor = discount_factor(compounding, yield_value, time, frequency)

    if compounding == Compounding.PERIODIC:
        if (
            frequency is None
            or isinstance(frequency, bool)
            or not isinstance(frequency, int)
            or frequency <= 0
        ):
            raise DomainError("frequency", "periodic compounding requires a positive frequency")
        base = 1.0 + yield_value / float(frequency)
        if base <= 0:
            raise DomainError("yield", "1 + y/m must be greater than zero")
        return time * (time + 1.0 / float(frequency)) * base ** (-float(frequency) * time - 2.0)
    if compounding == Compounding.CONTINUOUS:
        return time * time * factor

    base = 1.0 + yield_value * time
    if base <= 0:
        raise DomainError("yield", "1 + y*t must be greater than zero")
    return 2.0 * time * time * factor * factor * factor
