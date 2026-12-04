"""Structured bond-engine exceptions and error codes."""

from __future__ import annotations


class BondEngineError(Exception):
    """Base exception carrying a stable code, stage and field."""

    code: str

    def __init__(self, code: str, stage: str, field: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.stage = stage
        self.field = field
        self.message = message


class ValidationError(BondEngineError):
    """Raised for invalid inputs and values."""

    def __init__(self, field: str, message: str, stage: str = "validation") -> None:
        super().__init__("E_VALIDATION", stage, field, message)


class DateOrderError(BondEngineError):
    """Raised when a date interval has end before start."""

    def __init__(
        self,
        field: str = "date_range",
        message: str = "end date is before start date",
    ) -> None:
        super().__init__("E_DATE_ORDER", "validation", field, message)


class UnsupportedConventionError(BondEngineError):
    """Raised for unknown conventions."""

    def __init__(self, field: str, convention: str) -> None:
        super().__init__(
            "E_UNSUPPORTED_CONVENTION",
            "validation",
            field,
            f"Unsupported convention: {convention}",
        )
