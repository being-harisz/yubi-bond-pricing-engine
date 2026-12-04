"""Business-day conventions in units of calendar days and holidays."""

from __future__ import annotations

from datetime import date, timedelta

from bond_engine.conventions.calendars import Calendar
from bond_engine.errors import UnsupportedConventionError, ValidationError

SUPPORTED_BUSINESS_DAY_CONVENTIONS = frozenset(
    {"UNADJUSTED", "FOLLOWING", "MODIFIED_FOLLOWING", "PRECEDING"}
)


def adjust(value: date, bdc: str, calendar: Calendar) -> date:
    """Adjust a date according to ``bdc`` using the supplied holiday calendar."""
    if bdc not in SUPPORTED_BUSINESS_DAY_CONVENTIONS:
        raise UnsupportedConventionError("business_day_convention", bdc)
    if bdc == "UNADJUSTED":
        return value

    if bdc == "PRECEDING":
        adjusted = value
        while not calendar.is_business_day(adjusted):
            adjusted -= timedelta(days=1)
        return adjusted

    following = value
    while not calendar.is_business_day(following):
        following += timedelta(days=1)

    if bdc == "FOLLOWING":
        return following

    if following.month == value.month:
        return following

    preceding = value
    while not calendar.is_business_day(preceding):
        preceding -= timedelta(days=1)
    return preceding


def add_business_days(value: date, n: int, calendar: Calendar) -> date:
    """Move by ``n`` business days; n=0 returns the supplied date unchanged."""
    if isinstance(n, bool) or not isinstance(n, int):
        raise ValidationError("business_day_offset", "business-day offset must be an integer")

    if n == 0:
        return value

    step = 1 if n > 0 else -1
    remaining = abs(n)
    current = value
    while remaining:
        current += timedelta(days=step)
        if calendar.is_business_day(current):
            remaining -= 1
    return current
