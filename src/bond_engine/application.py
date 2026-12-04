"""P9 unified application workflow for yield, solver and curve pricing."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from pydantic import ValidationError as PydanticValidationError

from bond_engine.config import load_defaults
from bond_engine.errors import BondEngineError, ValidationError
from bond_engine.models import (
    ApplicationErrorRecord,
    Compounding,
    CouponScheduleSpec,
    PricingWorkflowRequest,
    UnifiedPricingResult,
)
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.curve import (
    CurveNode,
    ExtrapolationPolicy,
    InterpolationMethod,
    ZeroCurve,
)
from bond_engine.pricing.curve_pricer import price_bond_with_curve
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.pricing.yield_solver import solve_ytm
from bond_engine.risk.curve_risk import calculate_curve_risk
from bond_engine.risk.yield_risk import calculate_analytic_risk
from bond_engine.schedule.generator import generate_coupon_schedule


def _date_from_payload(value: object, field: str) -> date:
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValidationError(field, f"{field} must be an ISO date")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError(field, f"{field} must use YYYY-MM-DD") from exc


def _normalise_curve(payload: dict[str, object]) -> ZeroCurve:
    as_of_value = payload.get("as_of_date")
    as_of_date = _date_from_payload(as_of_value, "as_of_date") if as_of_value is not None else None

    nodes_payload = payload.get("nodes", payload.get("pillars"))
    if not isinstance(nodes_payload, list) or not nodes_payload:
        raise ValidationError("curve_input.nodes", "curve nodes are required")

    nodes: list[CurveNode] = []
    for node in nodes_payload:
        if not isinstance(node, dict):
            raise ValidationError("curve_input.nodes", "curve node must be an object")
        maturity_value = node.get("maturity_date")
        maturity_date = (
            _date_from_payload(maturity_value, "maturity_date")
            if maturity_value is not None
            else None
        )
        nodes.append(
            CurveNode(
                time=node.get("time"),
                maturity_time=node.get("maturity_time"),
                tenor_years=node.get("tenor_years"),
                maturity_date=maturity_date,
                zero_rate=node.get("zero_rate"),
                rate=node.get("rate"),
            )
        )

    defaults = load_defaults()
    interpolation = payload.get(
        "interpolation",
        defaults.get("curve_interpolation", InterpolationMethod.LOG_LINEAR_DF.value),
    )
    extrapolation = payload.get(
        "extrapolation",
        defaults.get("curve_extrapolation", ExtrapolationPolicy.ERROR.value),
    )
    compounding = payload.get("compounding", Compounding.CONTINUOUS.value)
    frequency = payload.get("frequency")
    return ZeroCurve(
        nodes,
        as_of_date,
        interpolation=interpolation,
        extrapolation=extrapolation,
        compounding=compounding,
        frequency=frequency,
    )


def _serialize_error(error: Exception) -> ApplicationErrorRecord:
    if isinstance(error, BondEngineError):
        return ApplicationErrorRecord(
            code=error.code,
            field=error.field,
            message=error.message,
            stage=error.stage,
        )
    if isinstance(error, PydanticValidationError):
        return ApplicationErrorRecord(
            code="E_VALIDATION",
            field="request",
            message=str(error),
            stage="validation",
        )
    return ApplicationErrorRecord(
        code="E_INTERNAL",
        field="application",
        message=str(error),
        stage="integration",
    )


def run_pricing_workflow(payload: dict[str, Any] | PricingWorkflowRequest) -> UnifiedPricingResult:
    """Execute one unified yield, solver or curve request through P2-P8 APIs."""
    try:
        request = (
            payload
            if isinstance(payload, PricingWorkflowRequest)
            else PricingWorkflowRequest.model_validate(payload)
        )
        spec: CouponScheduleSpec = request.bond
        schedule = generate_coupon_schedule(spec)
        cashflows = generate_cashflows(spec, schedule)
        task = request.task.upper()

        if task == "YIELD_TO_PRICE":
            if request.yield_input is None:
                raise ValidationError("yield_input", "yield_input is required")
            yield_input = request.yield_input
            convention = Compounding(str(yield_input.get("compounding", "PERIODIC")))
            frequency = yield_input.get("frequency")
            if convention == Compounding.PERIODIC and frequency is None:
                frequency = spec.coupon_frequency or 1
            dc = str(yield_input.get("discount_day_count") or spec.day_count)
            yield_value = yield_input.get("value")
            if not isinstance(yield_value, (int, float)) or isinstance(yield_value, bool):
                raise ValidationError("yield_input.value", "yield value must be real")
            result = price_yield(
                spec,
                schedule,
                cashflows,
                request.settlement_date,
                float(yield_value),
                convention,
                frequency,
                dc,
                trace=request.trace,
            )
            risk = None
            if request.include_risk:
                risk = calculate_analytic_risk(
                    spec,
                    schedule,
                    cashflows,
                    request.settlement_date,
                    float(yield_value),
                    convention,
                    frequency,
                    dc,
                ).model_dump()
            trace = (
                tuple(row.model_dump() for row in result.cash_flow_trace) if request.trace else ()
            )
            return UnifiedPricingResult(
                status="OK",
                bond_id=spec.bond_id,
                task=task,
                method="YIELD",
                settlement_date=request.settlement_date,
                clean_per100=result.clean_per100,
                dirty_per100=result.dirty_per100,
                accrued_per100=result.accrued_per100,
                clean_amount=result.clean_amount,
                dirty_amount=result.dirty_amount,
                accrued_amount=result.accrued_amount,
                yield_data={
                    "value": float(yield_value),
                    "compounding": convention.value,
                    "frequency": frequency,
                    "discount_day_count": dc,
                    "source": "input",
                },
                risk=risk,
                trace=trace,
                conventions={
                    "settlement": "explicit",
                    "discount_day_count": dc,
                    "include_settlement_date_flows": False,
                },
            )

        if task == "PRICE_TO_YIELD":
            if request.price_input is None:
                raise ValidationError("price_input", "price_input is required")
            price_input = request.price_input
            market_price = price_input.get("value")
            if not isinstance(market_price, (int, float)) or isinstance(market_price, bool):
                raise ValidationError("price_input.value", "market price must be real")
            yield_input = request.yield_input or {}
            convention = Compounding(str(yield_input.get("compounding", "PERIODIC")))
            frequency = yield_input.get("frequency")
            if convention == Compounding.PERIODIC and frequency is None:
                frequency = spec.coupon_frequency or 1
            dc = str(yield_input.get("discount_day_count") or spec.day_count)
            kind = str(price_input.get("kind", "DIRTY")).upper()
            solved = solve_ytm(
                spec,
                schedule,
                cashflows,
                request.settlement_date,
                float(market_price),
                kind,
                convention,
                frequency,
                dc,
            )
            repriced = price_yield(
                spec,
                schedule,
                cashflows,
                request.settlement_date,
                solved.yield_value,
                convention,
                frequency,
                dc,
                trace=request.trace,
            )
            risk = None
            if request.include_risk:
                risk = calculate_analytic_risk(
                    spec,
                    schedule,
                    cashflows,
                    request.settlement_date,
                    solved.yield_value,
                    convention,
                    frequency,
                    dc,
                ).model_dump()
            trace = (
                tuple(row.model_dump() for row in repriced.cash_flow_trace) if request.trace else ()
            )
            return UnifiedPricingResult(
                status="OK",
                bond_id=spec.bond_id,
                task=task,
                method="YIELD_SOLVER",
                settlement_date=request.settlement_date,
                clean_per100=repriced.clean_per100,
                dirty_per100=repriced.dirty_per100,
                accrued_per100=repriced.accrued_per100,
                clean_amount=repriced.clean_amount,
                dirty_amount=repriced.dirty_amount,
                accrued_amount=repriced.accrued_amount,
                yield_data={
                    "value": solved.yield_value,
                    "compounding": convention.value,
                    "frequency": frequency,
                    "discount_day_count": dc,
                    "source": "solved",
                    "iterations": solved.iterations,
                    "repricing_error_per100": solved.repricing_error_per100,
                },
                risk=risk,
                trace=trace,
                conventions={
                    "settlement": "explicit",
                    "discount_day_count": dc,
                    "include_settlement_date_flows": False,
                },
            )

        if task == "CURVE_TO_PRICE":
            if request.curve_input is None:
                raise ValidationError("curve_input", "curve_input is required")
            curve = _normalise_curve(request.curve_input)
            result = price_bond_with_curve(
                spec,
                schedule,
                cashflows,
                request.settlement_date,
                curve,
                trace=request.trace,
            )
            risk = None
            if request.include_risk:
                risk = calculate_curve_risk(
                    spec,
                    schedule,
                    cashflows,
                    request.settlement_date,
                    curve,
                ).model_dump()
            trace = (
                tuple(row.model_dump() for row in result.cash_flow_trace) if request.trace else ()
            )
            return UnifiedPricingResult(
                status="OK",
                bond_id=spec.bond_id,
                task=task,
                method="CURVE",
                settlement_date=request.settlement_date,
                clean_per100=result.clean_per100,
                dirty_per100=result.dirty_per100,
                accrued_per100=result.accrued_per100,
                clean_amount=result.clean_amount,
                dirty_amount=result.dirty_amount,
                accrued_amount=result.accrued_amount,
                risk=risk,
                trace=trace,
                conventions={
                    "curve_as_of_date": (
                        curve.as_of_date.isoformat() if curve.as_of_date is not None else None
                    ),
                    "curve_interpolation": curve.interpolation.value,
                    "curve_extrapolation": curve.extrapolation.value,
                    "curve_compounding": curve.compounding.value,
                    "curve_frequency": curve.frequency,
                },
            )

        raise ValidationError(
            "task",
            "task must be YIELD_TO_PRICE, PRICE_TO_YIELD or CURVE_TO_PRICE",
        )
    except (BondEngineError, PydanticValidationError, ValueError, KeyError, TypeError) as exc:
        bond_id = "UNKNOWN"
        if isinstance(payload, PricingWorkflowRequest):
            bond_id = payload.bond.bond_id
        elif isinstance(payload, dict):
            bond_payload = payload.get("bond")
            if isinstance(bond_payload, dict):
                bond_id = str(bond_payload.get("bond_id", "UNKNOWN"))
        task = (
            str(payload.task)
            if isinstance(payload, PricingWorkflowRequest)
            else str(payload.get("task", "UNKNOWN"))
        )
        return UnifiedPricingResult(
            status="ERROR",
            bond_id=bond_id,
            task=task,
            method="UNKNOWN",
            settlement_date=(
                payload.settlement_date if isinstance(payload, PricingWorkflowRequest) else date.min
            ),
            conventions={},
            error=_serialize_error(exc),
        )


def run_pricing_workflow_json(payload: str | bytes | Path) -> UnifiedPricingResult:
    """Deserialize JSON text or a JSON file and execute the unified workflow."""
    if isinstance(payload, Path):
        text = payload.read_text(encoding="utf-8-sig")
    elif isinstance(payload, str) and "\n" not in payload and payload.endswith(".json"):
        text = Path(payload).read_text(encoding="utf-8-sig")
    else:
        text = str(payload)
    import json

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return UnifiedPricingResult(
            status="ERROR",
            bond_id="UNKNOWN",
            task="UNKNOWN",
            method="UNKNOWN",
            settlement_date=date.min,
            conventions={},
            error=ApplicationErrorRecord(
                code="E_VALIDATION",
                field="json",
                message=f"invalid JSON: {exc.msg}",
                stage="validation",
            ),
        )
    return run_pricing_workflow(parsed)
