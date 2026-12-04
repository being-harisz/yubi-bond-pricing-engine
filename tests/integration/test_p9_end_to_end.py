"""P9 end-to-end integration tests across P0-P8 workflows."""

import json
from datetime import date

import pytest

from bond_engine.application import run_pricing_workflow, run_pricing_workflow_json
from bond_engine.batch.scalar import price_bond_batch
from bond_engine.demand.scenarios import (
    analyze_coupon_sensitivity,
    analyze_curve_scenarios,
    analyze_maturity_sensitivity,
    analyze_yield_sensitivity,
)
from bond_engine.models import (
    BatchPricingRequest,
    CouponScheduleSpec,
    DateGeneration,
)
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.curve import CurveNode, ZeroCurve
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.schedule.generator import generate_coupon_schedule


def spec_and_payload(face_value: float = 1000.0) -> tuple[CouponScheduleSpec, dict]:
    spec = CouponScheduleSpec(
        bond_id="P9-E2E",
        dated_date=date(2026, 1, 15),
        maturity_date=date(2029, 1, 15),
        coupon_frequency=1,
        coupon_rate=0.08,
        face_value=face_value,
        redemption_per100=100.0,
        day_count="ACT_ACT_ICMA",
        business_day_convention="UNADJUSTED",
        calendar_id="WEEKENDS_ONLY",
        eom=False,
        date_generation=DateGeneration.BACKWARD,
    )
    return spec, {
        "bond": spec.model_dump(mode="json"),
        "settlement_date": "2026-01-15",
    }


def test_unified_yield_price_and_risk_workflow() -> None:
    _, base = spec_and_payload()
    base.update(
        {
            "task": "YIELD_TO_PRICE",
            "yield_input": {
                "value": 0.10,
                "compounding": "PERIODIC",
                "frequency": 1,
                "discount_day_count": "ACT_ACT_ICMA",
            },
            "include_risk": True,
            "trace": True,
        }
    )
    first = run_pricing_workflow(base)
    second = run_pricing_workflow(base)
    assert first.status == "OK"
    assert first.method == "YIELD"
    assert first.dirty_per100 == pytest.approx(95.02629601803153, abs=1e-10)
    assert first.dirty_amount == pytest.approx(first.dirty_per100 * 10.0)
    assert first.risk is not None
    assert len(first.trace) == 3
    assert json.loads(first.model_dump_json()) == json.loads(second.model_dump_json())


def test_unified_solver_then_repricing_workflow() -> None:
    _, base = spec_and_payload()
    base.update(
        {
            "task": "PRICE_TO_YIELD",
            "price_input": {"kind": "DIRTY", "value": 95.02629601803153},
            "yield_input": {
                "compounding": "PERIODIC",
                "frequency": 1,
                "discount_day_count": "ACT_ACT_ICMA",
            },
            "include_risk": True,
        }
    )
    result = run_pricing_workflow(base)
    assert result.status == "OK"
    assert result.method == "YIELD_SOLVER"
    assert result.yield_data is not None
    assert result.yield_data["value"] == pytest.approx(0.10, abs=1e-10)


def test_unified_clean_solver_and_dirty_reprice_consistency() -> None:
    spec, base = spec_and_payload()
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    priced = price_yield(
        spec,
        schedule,
        cashflows,
        date(2026, 1, 15),
        0.10,
        "PERIODIC",
        1,
        "ACT_ACT_ICMA",
    )
    base.update(
        {
            "task": "PRICE_TO_YIELD",
            "price_input": {"kind": "DIRTY", "value": priced.dirty_per100},
            "yield_input": {"compounding": "PERIODIC", "frequency": 1},
        }
    )
    result = run_pricing_workflow(base)
    assert result.status == "OK"
    assert result.dirty_per100 == pytest.approx(priced.dirty_per100, abs=1e-10)


def test_unified_curve_pricing_and_risk() -> None:
    _, base = spec_and_payload()
    base.update(
        {
            "task": "CURVE_TO_PRICE",
            "curve_input": {
                "as_of_date": "2026-01-15",
                "nodes": [
                    {"maturity_date": "2026-01-15", "zero_rate": 0.05},
                    {"maturity_date": "2029-01-15", "zero_rate": 0.05},
                ],
                "interpolation": "LOG_LINEAR_DF",
                "extrapolation": "FLAT_ZERO",
                "compounding": "CONTINUOUS",
            },
            "include_risk": True,
            "trace": True,
        }
    )
    result = run_pricing_workflow(base)
    assert result.status == "OK"
    assert result.method == "CURVE"
    assert result.dirty_per100 > 0
    assert result.risk is not None
    assert len(result.trace) == 3


def test_batch_yield_and_curve_workflows() -> None:
    yield_request = BatchPricingRequest(
        request_id="YIELD",
        bond=spec_and_payload()[0],
        settlement_date=date(2026, 1, 15),
        method="YIELD",
        yield_value=0.10,
        compounding="PERIODIC",
        include_risk=True,
    )
    curve_request = BatchPricingRequest(
        request_id="CURVE",
        bond=spec_and_payload()[0],
        settlement_date=date(2026, 1, 15),
        method="CURVE",
        curve={
            "nodes": [{"time": 0.0, "zero_rate": 0.05}, {"time": 5.0, "zero_rate": 0.05}],
            "extrapolation": "FLAT_ZERO",
        },
        include_risk=True,
    )
    batch = price_bond_batch([yield_request, curve_request])
    assert batch.successful == 2
    assert batch.failed == 0
    assert [record.pricing_method for record in batch.records] == ["YIELD", "CURVE"]


def test_p8_scenarios_via_underlying_apis() -> None:
    spec, _ = spec_and_payload()
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    settlement = date(2026, 1, 15)
    yield_scenarios = analyze_yield_sensitivity(
        spec, schedule, cashflows, settlement, 0.10, [-0.01, 0.01]
    )
    coupon_scenarios = analyze_coupon_sensitivity(
        spec, settlement, 0.08, coupon_changes=[-0.01, 0.01], base_yield=0.10
    )
    maturity_scenarios = analyze_maturity_sensitivity(
        spec, settlement, maturity_days=[-365, 365], base_yield=0.10
    )
    curve = ZeroCurve(
        [CurveNode(time=0.0, zero_rate=0.05), CurveNode(time=5.0, zero_rate=0.05)],
        extrapolation="FLAT_ZERO",
    )
    curve_scenarios = analyze_curve_scenarios(
        spec, schedule, cashflows, settlement, curve, shifts_bp=[-100, 100]
    )
    assert len(yield_scenarios) == 2
    assert len(coupon_scenarios) == 2
    assert len(maturity_scenarios) == 2
    assert len(curve_scenarios) == 2


def test_invalid_workflow_and_partial_batch_failure() -> None:
    _, base = spec_and_payload()
    base.update({"task": "UNKNOWN"})
    result = run_pricing_workflow(base)
    assert result.status == "ERROR"
    assert result.error is not None
    assert result.error.code == "E_VALIDATION"

    valid = BatchPricingRequest(
        request_id="GOOD",
        bond=spec_and_payload()[0],
        settlement_date=date(2026, 1, 15),
        method="YIELD",
        yield_value=0.10,
    )
    batch = price_bond_batch([valid, {"request_id": "BAD"}])
    assert batch.successful == 1
    assert batch.failed == 1


def test_per100_actual_currency_and_determinism() -> None:
    spec, base = spec_and_payload(face_value=2500.0)
    base.update(
        {
            "task": "YIELD_TO_PRICE",
            "yield_input": {"value": 0.10, "compounding": "PERIODIC", "frequency": 1},
        }
    )
    one = run_pricing_workflow(base)
    two = run_pricing_workflow(base)
    assert one.dirty_amount == pytest.approx(one.dirty_per100 * 25.0)
    assert one.clean_amount == pytest.approx(one.clean_per100 * 25.0)
    assert one.model_dump(exclude={"yield_data"}) == two.model_dump(exclude={"yield_data"})


def test_malformed_json_returns_structured_error() -> None:
    result = run_pricing_workflow_json("{not-json")
    assert result.status == "ERROR"
    assert result.error is not None
    assert result.error.code == "E_VALIDATION"
    assert result.error.field == "json"


def test_unified_clean_price_solver_and_serialization_failure() -> None:
    spec, base = spec_and_payload()
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)
    priced = price_yield(
        spec,
        schedule,
        cashflows,
        date(2026, 1, 15),
        0.10,
        "PERIODIC",
        1,
        "ACT_ACT_ICMA",
    )
    base.update(
        {
            "task": "PRICE_TO_YIELD",
            "price_input": {"kind": "CLEAN", "value": priced.clean_per100},
            "yield_input": {
                "compounding": "PERIODIC",
                "frequency": 1,
                "discount_day_count": "ACT_ACT_ICMA",
            },
        }
    )
    solved = run_pricing_workflow(base)
    assert solved.status == "OK"
    assert solved.yield_data is not None
    assert solved.yield_data["value"] == pytest.approx(0.10, abs=1e-10)
    assert json.loads(solved.model_dump_json())

    invalid = dict(base)
    invalid["settlement_date"] = "2026-02-30"
    serialized = run_pricing_workflow(invalid)
    assert serialized.status == "ERROR"
    assert serialized.error is not None
