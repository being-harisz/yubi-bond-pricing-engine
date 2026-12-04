"""P7 deterministic scalar batch processing for yield and curve pricing."""

from __future__ import annotations

from datetime import date
from time import perf_counter_ns

from bond_engine.errors import BondEngineError, ValidationError
from bond_engine.models import (
    BatchBondError,
    BatchBondResult,
    BatchPricingRequest,
    BatchPricingResult,
    Compounding,
    CouponScheduleSpec,
)
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.curve import CurveNode, ZeroCurve
from bond_engine.pricing.curve_pricer import price_bond_with_curve
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.pricing.yield_solver import solve_ytm
from bond_engine.risk.curve_risk import calculate_curve_risk
from bond_engine.risk.yield_risk import calculate_analytic_risk
from bond_engine.schedule.generator import generate_coupon_schedule


def _normalise_request(item: BatchPricingRequest | dict | object) -> BatchPricingRequest:
    if isinstance(item, BatchPricingRequest):
        return item
    if isinstance(item, dict):
        return BatchPricingRequest.model_validate(item)
    raise ValidationError("batch_request", "batch request must be a model or dictionary")


def _normalise_curve(payload: dict[str, object]) -> ZeroCurve:
    as_of_value = payload.get("as_of_date")
    as_of_date = (
        date.fromisoformat(str(as_of_value))
        if isinstance(as_of_value, str)
        else as_of_value
        if isinstance(as_of_value, date)
        else None
    )

    normalized_nodes: list[CurveNode] = []
    for node in payload.get("nodes", payload.get("pillars", [])):
        if isinstance(node, CurveNode):
            normalized_nodes.append(node)
        elif isinstance(node, dict):
            node_payload = dict(node)
            maturity = node_payload.get("maturity_date")
            if isinstance(maturity, str):
                node_payload["maturity_date"] = date.fromisoformat(maturity)
            normalized_nodes.append(CurveNode(**node_payload))
        elif isinstance(node, (tuple, list)) and len(node) == 2:
            normalized_nodes.append(CurveNode(time=float(node[0]), zero_rate=float(node[1])))
        else:
            raise ValidationError("curve_nodes", "unsupported curve node format")

    return ZeroCurve(
        normalized_nodes,
        as_of_date,
        interpolation=payload.get("interpolation", "LOG_LINEAR_DF"),
        extrapolation=payload.get("extrapolation", "ERROR"),
        compounding=payload.get("compounding", "CONTINUOUS"),
        frequency=payload.get("frequency"),
    )


def _error(error: Exception) -> BatchBondError:
    if isinstance(error, BondEngineError):
        return BatchBondError(code=error.code, field=error.field, message=error.message)
    return BatchBondError(code="E_INTERNAL", field="batch", message=str(error))


def price_bond_batch(
    requests: list[BatchPricingRequest | dict | object],
) -> BatchPricingResult:
    """Price a collection of yield or curve requests in original order.

    A bad request is isolated and returned as a structured error record.
    Schedule/cashflow objects are cached by immutable request data within the batch.
    """
    started = perf_counter_ns()
    seen: set[str] = set()
    schedule_cache: dict[str, object] = {}
    cashflow_cache: dict[str, object] = {}
    curve_cache: dict[str, ZeroCurve] = {}
    records: list[BatchBondResult] = []

    for index, raw_item in enumerate(requests):
        item_started = perf_counter_ns()
        fallback_identifier = f"BOND-{index + 1}"
        if isinstance(raw_item, dict):
            bond_payload = raw_item.get("bond")
            fallback_identifier = str(
                raw_item.get("request_id")
                or raw_item.get("bond_id")
                or (bond_payload.get("bond_id") if isinstance(bond_payload, dict) else None)
                or fallback_identifier
            )
        elif isinstance(raw_item, BatchPricingRequest):
            fallback_identifier = (
                raw_item.request_id or raw_item.bond.bond_id or fallback_identifier
            )

        identifier = fallback_identifier
        if identifier in seen:
            identifier = f"{identifier}#{index + 1}"
        seen.add(identifier)
        method = "UNKNOWN"

        try:
            item = _normalise_request(raw_item)
            method = str(item.method).upper()
            identifier = item.request_id or item.bond.bond_id or fallback_identifier
            if sum(record.identifier == identifier for record in records) > 0:
                identifier = f"{identifier}#{index + 1}"

            spec: CouponScheduleSpec = item.bond
            schedule_key = repr(
                (
                    spec.dated_date,
                    spec.maturity_date,
                    spec.coupon_frequency,
                    spec.coupon_rate,
                    spec.redemption_per100,
                    spec.day_count,
                    spec.business_day_convention,
                    spec.calendar_id,
                    spec.eom,
                    spec.date_generation,
                    spec.first_coupon_date,
                    spec.next_to_last_coupon_date,
                )
            )
            schedule = schedule_cache.get(schedule_key)
            if schedule is None:
                schedule = generate_coupon_schedule(spec)
                schedule_cache[schedule_key] = schedule

            cashflow_key = repr((schedule_key, spec.face_value))
            cashflows = cashflow_cache.get(cashflow_key)
            if cashflows is None:
                cashflows = generate_cashflows(spec, schedule)
                cashflow_cache[cashflow_key] = cashflows

            if method == "YIELD":
                convention = Compounding(item.compounding)
                frequency = item.frequency
                if convention == Compounding.PERIODIC and frequency is None:
                    frequency = spec.coupon_frequency or 1
                discount_dc = item.discount_day_count or spec.day_count

                if item.market_price is not None:
                    solved = solve_ytm(
                        spec,
                        schedule,
                        cashflows,
                        item.settlement_date,
                        item.market_price,
                        item.price_kind,
                        convention,
                        frequency,
                        discount_dc,
                    )
                    yield_value = solved.yield_value
                else:
                    if item.yield_value is None:
                        raise ValidationError("yield", "yield_value or market_price is required")
                    yield_value = item.yield_value

                result = price_yield(
                    spec,
                    schedule,
                    cashflows,
                    item.settlement_date,
                    yield_value,
                    convention,
                    frequency,
                    discount_dc,
                    trace=item.trace,
                )
                risk: dict[str, object] | None = None
                if item.include_risk:
                    risk_result = calculate_analytic_risk(
                        spec,
                        schedule,
                        cashflows,
                        item.settlement_date,
                        yield_value,
                        convention,
                        frequency,
                        discount_dc,
                    )
                    risk = risk_result.model_dump()

                records.append(
                    BatchBondResult(
                        identifier=identifier,
                        index=index,
                        status="OK",
                        pricing_method="YIELD",
                        clean_per100=result.clean_per100,
                        dirty_per100=result.dirty_per100,
                        accrued_per100=result.accrued_per100,
                        clean_amount=result.clean_amount,
                        dirty_amount=result.dirty_amount,
                        accrued_amount=result.accrued_amount,
                        yield_value=yield_value,
                        compounding=convention.value,
                        frequency=frequency,
                        discount_day_count=discount_dc,
                        risk=risk,
                        processing_time_ms=(perf_counter_ns() - item_started) / 1e6,
                    )
                )
            elif method == "CURVE":
                if item.curve is None:
                    raise ValidationError("curve", "curve market data is required")
                curve_key = repr(item.curve)
                curve = curve_cache.get(curve_key)
                if curve is None:
                    curve = _normalise_curve(item.curve)
                    curve_cache[curve_key] = curve

                result = price_bond_with_curve(
                    spec,
                    schedule,
                    cashflows,
                    item.settlement_date,
                    curve,
                    trace=item.trace,
                )
                risk = None
                if item.include_risk:
                    risk_result = calculate_curve_risk(
                        spec,
                        schedule,
                        cashflows,
                        item.settlement_date,
                        curve,
                    )
                    risk = risk_result.model_dump()

                records.append(
                    BatchBondResult(
                        identifier=identifier,
                        index=index,
                        status="OK",
                        pricing_method="CURVE",
                        clean_per100=result.clean_per100,
                        dirty_per100=result.dirty_per100,
                        accrued_per100=result.accrued_per100,
                        clean_amount=result.clean_amount,
                        dirty_amount=result.dirty_amount,
                        accrued_amount=result.accrued_amount,
                        risk=risk,
                        processing_time_ms=(perf_counter_ns() - item_started) / 1e6,
                    )
                )
            else:
                raise ValidationError("method", "batch method must be YIELD or CURVE")
        except Exception as exc:
            error = _error(exc)
            records.append(
                BatchBondResult(
                    identifier=identifier,
                    index=index,
                    status="ERROR",
                    pricing_method=method,
                    error=error,
                    processing_time_ms=(perf_counter_ns() - item_started) / 1e6,
                )
            )

    total_ns = perf_counter_ns() - started
    successful = sum(record.status == "OK" for record in records)
    failed = len(records) - successful
    total_ms = total_ns / 1e6
    average_ms = total_ms / len(records) if records else 0.0
    return BatchPricingResult(
        records=tuple(records),
        total=len(records),
        successful=successful,
        failed=failed,
        total_processing_time_ms=total_ms,
        average_processing_time_ms=average_ms,
    )
