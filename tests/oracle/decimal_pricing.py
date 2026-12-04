"""Independent high-precision Decimal oracle for P3 regular pricing tests."""

from __future__ import annotations

from decimal import Decimal, getcontext

getcontext().prec = 50


def periodic_dirty_price_decimal(
    cashflows: list[tuple[int, Decimal]],
    yield_value: Decimal,
    frequency: int,
) -> Decimal:
    """Calculate a regular periodic-pricing dirty value without production functions."""
    base = Decimal(1) + yield_value / Decimal(frequency)
    periods: list[Decimal] = []
    for period_index, amount in cashflows:
        exponent = -Decimal(period_index)
        discount = base**exponent
        periods.append(Decimal(amount) * discount)
    total = Decimal(0)
    for value in periods:
        total += value
    return total


def periodic_dirty_price_times_decimal(
    times_and_amounts: list[tuple[Decimal, Decimal]],
    yield_value: Decimal,
    frequency: int,
) -> Decimal:
    """Calculate a periodic dirty price from independently supplied exact times."""
    total = Decimal(0)
    for time_years, amount in times_and_amounts:
        base = Decimal(1) + yield_value / Decimal(frequency)
        discount = base ** (-Decimal(frequency) * time_years)
        total += amount * discount
    return total


def street_dirty_price_decimal(
    coupon_per100: Decimal,
    principal_per100: Decimal,
    frequency: int,
    maturity_periods: int,
    yield_value: Decimal,
) -> Decimal:
    """Calculate the regular street-formula periodic dirty price independently."""
    base = Decimal(1) + yield_value / Decimal(frequency)
    total = Decimal(0)
    for period in range(1, maturity_periods + 1):
        amount = coupon_per100
        if period == maturity_periods:
            amount += principal_per100
        discount = base ** (-Decimal(period))
        total += amount * discount
    return total
