"""Deterministic valid and malformed bond input generation for P4 validation."""

from __future__ import annotations

import calendar
import random
from dataclasses import dataclass
from datetime import date, timedelta

from bond_engine.errors import ValidationError
from bond_engine.models import Compounding, CouponScheduleSpec, DateGeneration
from bond_engine.schedule.generator import add_months, is_month_end

SUPPORTED_DAY_COUNTS = (
    "ACT_360",
    "ACT_365F",
    "THIRTY_360_BOND_BASIS",
    "THIRTY_E_360",
    "ACT_ACT_ISDA",
    "ACT_ACT_ICMA",
)
SUPPORTED_BUSINESS_DAYS = (
    "UNADJUSTED",
    "FOLLOWING",
    "MODIFIED_FOLLOWING",
    "PRECEDING",
)
SUPPORTED_COMPOUNDING = (
    Compounding.PERIODIC,
    Compounding.CONTINUOUS,
    Compounding.SIMPLE,
)


@dataclass(frozen=True)
class GeneratedBond:
    """A reproducible bond input and independent market yield record."""

    bond_id: str
    spec: CouponScheduleSpec
    settlement_date: date
    yield_value: float
    compounding: Compounding
    compounding_frequency: int | None
    discount_day_count: str
    seed: int


def _month_end(value: date) -> date:
    return date(value.year, value.month, calendar.monthrange(value.year, value.month)[1])


def _valid_maturity(settlement: date, rng: random.Random) -> date:
    mode = rng.randrange(5)
    if mode == 0:
        return settlement + timedelta(days=rng.randint(5, 365))
    if mode == 1:
        return settlement + timedelta(days=rng.randint(365, 365 * 40))
    if mode == 2:
        maturity_year = settlement.year + rng.randint(2, 40)
        maturity_month = rng.choice((1, 2, 6, 12))
        last_day = calendar.monthrange(maturity_year, maturity_month)[1]
        return date(maturity_year, maturity_month, rng.randint(1, last_day))
    if mode == 3:
        # Leap-year Feb 29 maturity within 40 years
        candidates = [
            date(year, 2, 29)
            for year in range(settlement.year + 1, settlement.year + 41)
            if calendar.isleap(year)
        ]
        if candidates:
            return rng.choice(candidates)
    return settlement + timedelta(days=rng.randint(366, 365 * 40))


def generate_invalid_bonds(count: int, seed: int) -> list[CouponScheduleSpec]:
    """Generate deliberately malformed specs for validation error-handling tests."""
    if count < 0:
        raise ValidationError("count", "invalid record count must be non-negative")
    rng = random.Random(seed)
    records: list[CouponScheduleSpec] = []
    malformed: list[dict[str, object]] = [
        {
            "bond_id": "INVALID-MATURITY",
            "maturity_date": date(2020, 1, 1),
            "dated_date": date(2024, 1, 1),
        },
        {"bond_id": "INVALID-FREQUENCY", "coupon_frequency": 3},
        {"bond_id": "INVALID-DAY-COUNT", "day_count": "UNKNOWN"},
        {"bond_id": "INVALID-FACE", "face_value": 0.0},
        {"bond_id": "INVALID-RATE", "coupon_rate": -0.01},
        {"bond_id": "INVALID-ZERO-FREQ", "coupon_rate": 0.0, "coupon_frequency": 2},
    ]
    base = {
        "bond_id": "INVALID",
        "dated_date": date(2024, 1, 1),
        "maturity_date": date(2029, 1, 1),
        "coupon_frequency": 2,
        "coupon_rate": 0.08,
        "face_value": 1000.0,
        "redemption_per100": 100.0,
        "day_count": "ACT_ACT_ICMA",
        "business_day_convention": "UNADJUSTED",
        "calendar_id": "WEEKENDS_ONLY",
        "eom": False,
        "date_generation": DateGeneration.BACKWARD,
    }
    for index in range(count):
        values = dict(base)
        values.update(malformed[rng.randrange(len(malformed))])
        values["bond_id"] = f"INVALID-{seed}-{index}"
        records.append(CouponScheduleSpec.model_validate(values))
    return records


def generate_random_bonds(
    count: int,
    seed: int,
    include_invalid: bool = False,
) -> list[CouponScheduleSpec | GeneratedBond]:
    """Generate deterministic valid bonds independently of pricing logic.

    ``include_invalid`` optionally appends malformed specs for error-handling tests;
    valid differential comparisons must use ``include_invalid=False``.
    """
    if count < 0:
        raise ValidationError("count", "bond count must be non-negative")
    rng = random.Random(seed)
    generated: list[GeneratedBond] = []

    for index in range(count):
        settlement_year = rng.randint(2018, 2060)
        settlement = date(settlement_year, rng.randint(1, 12), rng.randint(1, 28))
        if index % 17 == 0:
            settlement = date(settlement_year, settlement.month, 28)
        elif index % 29 == 0:
            settlement = date(settlement_year, settlement.month, 1)

        maturity = _valid_maturity(settlement, rng)
        if maturity <= settlement:
            maturity = settlement + timedelta(days=rng.randint(30, 365 * 40))

        frequency = rng.choice((1, 2, 4, 12))
        coupon_rate = 0.0 if index % 23 == 0 else rng.randint(1, 150) / 1000.0
        date_generation = rng.choice((DateGeneration.BACKWARD, DateGeneration.FORWARD))
        eom = bool(rng.getrandbits(1))

        if index % 11 == 0 and coupon_rate > 0:
            # Generate an exact regular schedule with settlement on dated_date or a coupon date.
            months = 12 // frequency
            if eom:
                maturity = _month_end(maturity)
            tenors = rng.randint(2, max(2, min(40 * frequency, 20)))
            dated = add_months(
                maturity,
                -tenors * months,
                anchor_day=maturity.day,
                eom=eom and is_month_end(maturity),
            )
            step = rng.randrange(tenors)
            settlement = (
                dated
                if step == 0
                else add_months(
                    maturity,
                    -(tenors - step) * months,
                    anchor_day=maturity.day,
                    eom=eom and is_month_end(maturity),
                )
            )
        else:
            dated = settlement - timedelta(days=rng.randint(1, 365 * 2))
            if dated >= maturity:
                dated = maturity - timedelta(days=rng.randint(1, 365))
            if eom:
                if date_generation == DateGeneration.BACKWARD:
                    maturity = _month_end(maturity)
                else:
                    dated = _month_end(dated)
                    if dated >= settlement:
                        settlement = dated
                    if settlement >= maturity:
                        maturity = settlement + timedelta(days=rng.randint(10, 365))

        if index % 13 == 0:
            settlement = dated

        yield_value = rng.uniform(-0.01, 0.30)
        if index % 19 == 0:
            yield_value = rng.uniform(-0.01, -0.0001)
        if index % 31 == 0:
            yield_value = coupon_rate

        day_count = rng.choice(SUPPORTED_DAY_COUNTS)
        business_day = rng.choice(SUPPORTED_BUSINESS_DAYS)

        calendar_id = "WEEKENDS_ONLY"
        if date(2024, 1, 10) <= dated and maturity <= date(2027, 12, 20) and rng.randrange(4) == 0:
            calendar_id = "IN"

        compounding = rng.choice(SUPPORTED_COMPOUNDING)
        if coupon_rate == 0:
            compounding_frequency = (
                rng.choice((1, 2, 4, 12)) if compounding == Compounding.PERIODIC else None
            )
        else:
            compounding_frequency = frequency

        discount_day_count = rng.choice(SUPPORTED_DAY_COUNTS)
        redemption = 100.0

        spec = CouponScheduleSpec(
            bond_id=f"P4-{seed}-{index}",
            dated_date=dated,
            maturity_date=maturity,
            coupon_frequency=None if coupon_rate == 0 else frequency,
            coupon_rate=coupon_rate,
            face_value=rng.choice((100.0, 1000.0, 7500.0)),
            redemption_per100=redemption,
            day_count=day_count,
            business_day_convention=business_day,
            calendar_id=calendar_id,
            eom=eom,
            date_generation=date_generation,
        )
        generated.append(
            GeneratedBond(
                bond_id=spec.bond_id,
                spec=spec,
                settlement_date=settlement,
                yield_value=yield_value,
                compounding=compounding,
                compounding_frequency=compounding_frequency,
                discount_day_count=discount_day_count,
                seed=seed,
            )
        )

    if include_invalid:
        invalid = generate_invalid_bonds(count // 20, seed)
        return generated + invalid
    return generated
