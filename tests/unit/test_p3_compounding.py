"""P3 compounding discount-factor and derivative tests."""

import math

import pytest

from bond_engine.errors import DomainError, UnsupportedConventionError
from bond_engine.models import Compounding
from bond_engine.pricing.compounding import (
    discount_factor,
    discount_factor_derivative,
    discount_factor_second_derivative,
)


@pytest.mark.parametrize(
    "convention", [Compounding.PERIODIC, Compounding.CONTINUOUS, Compounding.SIMPLE]
)
def test_df_at_zero_time(convention: Compounding) -> None:
    assert discount_factor(convention, -0.01, 0.0, 2) == 1.0


def test_periodic_negative_yield_and_monotonicity() -> None:
    low = discount_factor(Compounding.PERIODIC, -0.01, 2.0, 2)
    high = discount_factor(Compounding.PERIODIC, 0.10, 2.0, 2)
    assert low > high


def test_continuous_and_simple_negative_yields() -> None:
    assert discount_factor(Compounding.CONTINUOUS, -0.02, 3.0) > 1.0
    assert discount_factor(Compounding.SIMPLE, -0.02, 3.0) > 1.0


@pytest.mark.parametrize(
    "convention,frequency",
    [(Compounding.PERIODIC, 2), (Compounding.CONTINUOUS, None), (Compounding.SIMPLE, None)],
)
def test_derivatives_against_central_difference(
    convention: Compounding, frequency: int | None
) -> None:
    y = 0.05
    t = 2.5
    h_first = 1e-6
    h_second = 1e-4

    plus_first = discount_factor(convention, y + h_first, t, frequency)
    minus_first = discount_factor(convention, y - h_first, t, frequency)
    plus_second = discount_factor(convention, y + h_second, t, frequency)
    minus_second = discount_factor(convention, y - h_second, t, frequency)
    center = discount_factor(convention, y, t, frequency)

    numerical_first = (plus_first - minus_first) / (2 * h_first)
    numerical_second = (plus_second - 2 * center + minus_second) / (h_second * h_second)

    assert discount_factor_derivative(convention, y, t, frequency) == pytest.approx(
        numerical_first, rel=1e-6, abs=1e-8
    )
    assert discount_factor_second_derivative(convention, y, t, frequency) == pytest.approx(
        numerical_second, rel=1e-5, abs=1e-8
    )


def test_periodic_domain() -> None:
    with pytest.raises(DomainError):
        discount_factor(Compounding.PERIODIC, -2.0, 1.0, 1)


def test_simple_domain() -> None:
    with pytest.raises(DomainError):
        discount_factor(Compounding.SIMPLE, -1.0, 2.0)


def test_unknown_convention() -> None:
    with pytest.raises(UnsupportedConventionError):
        discount_factor("UNKNOWN", 0.05, 1.0)


@pytest.mark.parametrize("frequency", [True, 2.0, "2", None, 0])
def test_periodic_rejects_invalid_frequency(frequency) -> None:
    with pytest.raises(DomainError):
        discount_factor(Compounding.PERIODIC, 0.05, 1.0, frequency)


def test_derivative_functions_return_finite_values() -> None:
    value = discount_factor_second_derivative(Compounding.CONTINUOUS, 0.05, 4.0)
    assert math.isfinite(value)
