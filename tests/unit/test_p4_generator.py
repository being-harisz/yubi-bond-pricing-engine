"""P4 deterministic random-bond generator tests."""

import pytest

from bond_engine.errors import ValidationError
from bond_engine.validation.generator import generate_invalid_bonds, generate_random_bonds


def test_p4_generator_is_deterministic() -> None:
    first = generate_random_bonds(100, seed=42)
    second = generate_random_bonds(100, seed=42)
    assert first == second


def test_p4_generator_ranges_and_supported_conventions() -> None:
    records = generate_random_bonds(500, seed=20260612)
    assert len(records) == 500
    assert any(record.spec.coupon_rate == 0 for record in records)
    assert any(record.spec.coupon_frequency in (1, 2, 4, 12) for record in records)
    assert any(record.spec.maturity_date > record.settlement_date for record in records)
    assert any(record.spec.eom for record in records)
    assert any(not record.spec.eom for record in records)


def test_p4_invalid_records_are_optional_and_seeded() -> None:
    records = generate_random_bonds(100, seed=7, include_invalid=True)
    assert len(records) >= 100
    invalid = generate_invalid_bonds(10, seed=7)
    assert len(invalid) == 10


def test_p4_generator_rejects_negative_count() -> None:
    with pytest.raises(ValidationError):
        generate_random_bonds(-1, seed=1)
