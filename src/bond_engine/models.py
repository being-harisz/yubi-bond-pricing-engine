"""Pydantic data models shared by P2 schedule and cash-flow generation."""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class DateGeneration(StrEnum):
    """Supported coupon schedule date-generation directions."""

    FORWARD = "FORWARD"
    BACKWARD = "BACKWARD"


class StubType(StrEnum):
    """Classification for irregular coupon periods."""

    NONE = "NONE"
    SHORT_FIRST = "SHORT_FIRST"
    SHORT_FINAL = "SHORT_FINAL"


class CouponScheduleSpec(BaseModel):
    """Validated contractual inputs used to generate unadjusted coupon boundaries."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bond_id: str = Field(min_length=1)
    dated_date: date
    maturity_date: date
    coupon_frequency: int | None
    coupon_rate: float
    face_value: float
    redemption_per100: float = 100.0
    day_count: str
    business_day_convention: str
    calendar_id: str
    eom: bool
    date_generation: DateGeneration = DateGeneration.BACKWARD
    first_coupon_date: date | None = None
    next_to_last_coupon_date: date | None = None


class SchedulePeriod(BaseModel):
    """One unadjusted coupon period plus its adjusted payment date."""

    model_config = ConfigDict(frozen=True)

    period_number: int
    accrual_start: date
    accrual_end: date
    payment_date_unadjusted: date
    payment_date: date
    reference_start: date
    reference_end: date
    regular: bool
    stub_type: StubType


class CouponSchedule(BaseModel):
    """Immutable generated schedule independent of face value and settlement."""

    model_config = ConfigDict(frozen=True)

    periods: tuple[SchedulePeriod, ...]
    dated_date: date
    maturity_date: date
    coupon_frequency: int | None
    regular_first_period: bool
    regular_final_period: bool
    date_generation: DateGeneration
    eom: bool


class CouponCashFlowRow(BaseModel):
    """Per-period coupon and principal values in per-100 and currency units."""

    model_config = ConfigDict(frozen=True)

    period_number: int
    accrual_start: date
    accrual_end: date
    payment_date_unadjusted: date
    payment_date: date
    coupon_per100: float
    principal_per100: float
    total_per100: float
    coupon_amount: float
    principal_amount: float
    total_amount: float


class Compounding(StrEnum):
    """Yield compounding conventions supported by Mode A."""

    PERIODIC = "PERIODIC"
    CONTINUOUS = "CONTINUOUS"
    SIMPLE = "SIMPLE"


class YieldCashFlowTrace(BaseModel):
    """Per-cash-flow trace for Mode A yield-based pricing."""

    model_config = ConfigDict(frozen=True)

    period_number: int
    accrual_start: date
    accrual_end: date
    payment_date: date
    coupon_per100: float
    principal_per100: float
    total_per100: float
    discount_time: float
    discount_factor: float
    present_value_per100: float


class YieldPricingResult(BaseModel):
    """Immutable full-precision result for yield-based Mode A pricing."""

    model_config = ConfigDict(frozen=True)

    bond_id: str
    status: str = "OK"
    dirty_per100: float
    clean_per100: float
    accrued_per100: float
    dirty_amount: float
    clean_amount: float
    accrued_amount: float
    yield_value: float
    compounding: Compounding
    frequency: int | None
    discount_day_count: str
    settlement_date: date
    cash_flow_trace: tuple[YieldCashFlowTrace, ...] = ()


class CouponCashFlowSchedule(BaseModel):
    """Complete fixed-rate coupon and redemption schedule before settlement filtering."""

    model_config = ConfigDict(frozen=True)

    bond_id: str
    face_value: float
    coupon_rate: float
    redemption_per100: float
    rows: tuple[CouponCashFlowRow, ...]


class YieldSolverResult(BaseModel):
    """Immutable result of solving a market price for Mode A yield."""

    model_config = ConfigDict(frozen=True)

    bond_id: str
    status: str = "OK"
    yield_value: float
    compounding: Compounding
    frequency: int | None
    discount_day_count: str
    settlement_date: date
    market_price_per100: float
    market_price_kind: str
    target_dirty_per100: float
    repricing_error_per100: float
    iterations: int
    converged: bool


class RiskResult(BaseModel):
    """Analytic yield-risk measures for a per-100 dirty bond price."""

    model_config = ConfigDict(frozen=True)

    method: str = "ANALYTIC_YIELD"
    macaulay_duration: float
    modified_duration: float
    convexity: float
    dv01_per100: float
    dv01_amount: float


class DV01Result(BaseModel):
    """Dollar value of a one-basis-point yield change in both reporting units."""

    model_config = ConfigDict(frozen=True)

    dv01_per100: float
    dv01_amount: float


class CurveCashFlowTrace(BaseModel):
    """Per-cash-flow curve-based valuation trace."""

    model_config = ConfigDict(frozen=True)

    period_number: int
    payment_date: date
    coupon_per100: float
    principal_per100: float
    total_per100: float
    time_to_payment: float
    curve_time: float
    zero_rate: float
    discount_factor: float
    present_value_per100: float


class CurvePricingResult(BaseModel):
    """Immutable result for valuation with a zero-coupon curve."""

    model_config = ConfigDict(frozen=True)

    bond_id: str
    status: str = "OK"
    method: str = "CURVE_ZERO"
    dirty_per100: float
    clean_per100: float
    accrued_per100: float
    dirty_amount: float
    clean_amount: float
    accrued_amount: float
    settlement_date: date
    cash_flow_trace: tuple[CurveCashFlowTrace, ...] = ()


class CurveRiskResult(BaseModel):
    """Curve-based parallel-shift duration, convexity and DV01."""

    model_config = ConfigDict(frozen=True)

    method: str = "BUMP_CURVE"
    effective_duration: float
    convexity: float
    dv01_per100: float
    dv01_amount: float
    bump_bp: float


class BatchPricingRequest(BaseModel):
    """One yield- or curve-based request processed by the P7 batch API."""

    model_config = ConfigDict(frozen=True)

    bond: CouponScheduleSpec
    settlement_date: date
    method: str = "YIELD"
    request_id: str | None = None
    yield_value: float | None = None
    market_price: float | None = None
    price_kind: str = "DIRTY"
    compounding: str = "PERIODIC"
    frequency: int | None = None
    discount_day_count: str | None = None
    curve: dict[str, object] | None = None
    include_risk: bool = False
    trace: bool = False


class BatchBondError(BaseModel):
    """Structured error attached to one failed batch item."""

    model_config = ConfigDict(frozen=True)

    code: str
    field: str
    message: str


class BatchBondResult(BaseModel):
    """One success or error record in original batch order."""

    model_config = ConfigDict(frozen=True)

    identifier: str
    index: int
    status: str
    pricing_method: str
    clean_per100: float | None = None
    dirty_per100: float | None = None
    accrued_per100: float | None = None
    clean_amount: float | None = None
    dirty_amount: float | None = None
    accrued_amount: float | None = None
    yield_value: float | None = None
    compounding: str | None = None
    frequency: int | None = None
    discount_day_count: str | None = None
    risk: dict[str, object] | None = None
    error: BatchBondError | None = None
    processing_time_ms: float


class BatchPricingResult(BaseModel):
    """Ordered batch records and aggregate execution statistics."""

    model_config = ConfigDict(frozen=True)

    records: tuple[BatchBondResult, ...]
    total: int
    successful: int
    failed: int
    total_processing_time_ms: float
    average_processing_time_ms: float


class YieldSensitivityResult(BaseModel):
    """One yield-shock scenario and its repricing/approximation metrics."""

    model_config = ConfigDict(frozen=True)

    shock_decimal: float
    shock_bp: float
    shocked_yield: float
    clean_per100: float
    dirty_per100: float
    clean_amount: float
    dirty_amount: float
    price_change_per100: float
    price_change_percent: float
    duration_approx_per100: float
    convexity_approx_per100: float
    duration_error_per100: float
    convexity_error_per100: float


class CouponSensitivityResult(BaseModel):
    """One independently rebuilt coupon-rate scenario."""

    model_config = ConfigDict(frozen=True)

    coupon_rate: float
    coupon_frequency: int | None
    clean_per100: float
    dirty_per100: float
    price_change_per100: float
    price_change_percent: float
    coupon_change_decimal: float


class MaturitySensitivityResult(BaseModel):
    """One independently rebuilt maturity-date scenario."""

    model_config = ConfigDict(frozen=True)

    maturity_date: date
    maturity_change_days: int
    clean_per100: float
    dirty_per100: float
    price_change_per100: float
    price_change_percent: float


class CurveScenarioResult(BaseModel):
    """One parallel curve-shift repricing and approximation."""

    model_config = ConfigDict(frozen=True)

    shock_decimal: float
    shock_bp: float
    clean_per100: float
    dirty_per100: float
    clean_amount: float
    dirty_amount: float
    price_change_per100: float
    price_change_percent: float
    duration_approx_per100: float
    convexity_approx_per100: float
    duration_error_per100: float
    convexity_error_per100: float


class ElasticityResult(BaseModel):
    """Finite-difference price elasticities for P8 scenarios."""

    model_config = ConfigDict(frozen=True)

    yield_price_elasticity: float
    coupon_price_elasticity: float | None


class PricingWorkflowRequest(BaseModel):
    """Unified P9 input for yield, solver and curve pricing workflows."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bond: CouponScheduleSpec
    settlement_date: date
    task: str
    yield_input: dict[str, object] | None = None
    price_input: dict[str, object] | None = None
    curve_input: dict[str, object] | None = None
    include_risk: bool = False
    trace: bool = False


class ApplicationErrorRecord(BaseModel):
    """Structured P9 application error serialization."""

    model_config = ConfigDict(frozen=True)

    code: str
    field: str
    message: str
    stage: str


class UnifiedPricingResult(BaseModel):
    """Structured P9 application result across yield and curve workflows."""

    model_config = ConfigDict(frozen=True)

    status: str
    bond_id: str
    task: str
    method: str
    settlement_date: date
    clean_per100: float | None = None
    dirty_per100: float | None = None
    accrued_per100: float | None = None
    clean_amount: float | None = None
    dirty_amount: float | None = None
    accrued_amount: float | None = None
    yield_data: dict[str, object] | None = None
    risk: dict[str, object] | None = None
    trace: tuple[dict[str, object], ...] = ()
    conventions: dict[str, object]
    error: ApplicationErrorRecord | None = None
