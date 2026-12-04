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


class ScheduleError(BondEngineError):
    """Raised when a coupon schedule cannot be generated or is inconsistent."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__("E_SCHEDULE", "schedule", field, message)


class DomainError(BondEngineError):
    """Raised when a compounding or discount-domain condition is invalid."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__("E_DOMAIN", "compounding", field, message)


class SolverNoBracketError(BondEngineError):
    """Raised when the requested price is outside the allowed yield bracket."""

    def __init__(self, message: str = "target price is not bracketed") -> None:
        super().__init__("E_SOLVER_NO_BRACKET", "solver", "yield", message)


class SolverNoConvergenceError(BondEngineError):
    """Raised when the safeguarded Newton/bisection solver exhausts its iteration limit."""

    def __init__(self, message: str = "yield solver did not converge") -> None:
        super().__init__("E_SOLVER_NO_CONVERGENCE", "solver", "yield", message)


class ExtrapolationError(BondEngineError):
    """Raised when a curve query is outside its nodes and extrapolation is rejected."""

    def __init__(
        self, field: str = "curve_time", message: str = "curve extrapolation is disabled"
    ) -> None:
        super().__init__("E_EXTRAPOLATION", "curve", field, message)


class NoMarketDataError(BondEngineError):
    """Raised when required curve market data is unavailable or predates settlement."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__("E_NO_MARKET_DATA", "curve", field, message)
