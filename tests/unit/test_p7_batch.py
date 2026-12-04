"""P7 batch processing, export and benchmark tests."""

import csv
import json
from datetime import date

import pytest

from bond_engine.batch.exports import export_batch_csv, export_batch_json
from bond_engine.batch.scalar import price_bond_batch
from bond_engine.benchmark.runner import generate_benchmark_requests, run_batch_benchmark
from bond_engine.models import BatchPricingRequest, Compounding, CouponScheduleSpec, DateGeneration
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.curve import CurveNode, ZeroCurve
from bond_engine.pricing.curve_pricer import price_bond_with_curve
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.schedule.generator import generate_coupon_schedule


def yield_request(identifier: str = "BOND-1", face_value: float = 1000.0):
    spec = CouponScheduleSpec(
        bond_id=identifier,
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
    return BatchPricingRequest(
        request_id=identifier,
        bond=spec,
        settlement_date=date(2026, 1, 15),
        method="YIELD",
        yield_value=0.10,
        compounding="PERIODIC",
        frequency=1,
        discount_day_count="ACT_ACT_ICMA",
        include_risk=True,
    )


def curve_request(identifier: str = "CURVE-1"):
    spec = CouponScheduleSpec(
        bond_id=identifier,
        dated_date=date(2026, 1, 15),
        maturity_date=date(2029, 1, 15),
        coupon_frequency=1,
        coupon_rate=0.08,
        face_value=1000.0,
        redemption_per100=100.0,
        day_count="ACT_ACT_ICMA",
        business_day_convention="UNADJUSTED",
        calendar_id="WEEKENDS_ONLY",
        eom=False,
    )
    return BatchPricingRequest(
        request_id=identifier,
        bond=spec,
        settlement_date=date(2026, 1, 15),
        method="CURVE",
        curve={
            "nodes": [
                {"time": 0.0, "zero_rate": 0.05},
                {"time": 5.0, "zero_rate": 0.05},
            ],
            "interpolation": "LOG_LINEAR_DF",
            "extrapolation": "FLAT_ZERO",
        },
        include_risk=True,
    )


def test_empty_batch() -> None:
    result = price_bond_batch([])
    assert result.total == 0
    assert result.successful == 0
    assert result.failed == 0
    assert result.average_processing_time_ms == 0.0


def test_single_and_mixed_success_batch() -> None:
    result = price_bond_batch([yield_request(), curve_request("CURVE-2")])
    assert result.total == 2
    assert result.successful == 2
    assert [record.identifier for record in result.records] == ["BOND-1", "CURVE-2"]
    assert all(record.status == "OK" for record in result.records)


def test_mixed_invalid_request_isolated() -> None:
    invalid = yield_request("INVALID")
    invalid = invalid.model_copy(update={"settlement_date": date(2025, 1, 1)})
    result = price_bond_batch([yield_request("GOOD"), invalid])
    assert result.successful == 1
    assert result.failed == 1
    assert result.records[0].status == "OK"
    assert result.records[1].status == "ERROR"
    assert result.records[1].error is not None


def test_malformed_request_does_not_abort_batch() -> None:
    result = price_bond_batch([yield_request("GOOD"), {"request_id": "BAD"}])
    assert result.successful == 1
    assert result.failed == 1
    assert result.records[1].status == "ERROR"
    assert result.records[1].error is not None


def test_duplicate_ids_get_unique_result_identifiers() -> None:
    result = price_bond_batch([yield_request("DUP"), yield_request("DUP")])
    assert len({record.identifier for record in result.records}) == 2


def test_batch_matches_individual_yield_pricing() -> None:
    request = yield_request(face_value=2500.0)
    batch = price_bond_batch([request])
    record = batch.records[0]

    schedule = generate_coupon_schedule(request.bond)
    cashflows = generate_cashflows(request.bond, schedule)
    individual = price_yield(
        request.bond,
        schedule,
        cashflows,
        request.settlement_date,
        0.10,
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    )
    assert record.dirty_per100 == pytest.approx(individual.dirty_per100, abs=1e-12)
    assert record.dirty_amount == pytest.approx(individual.dirty_amount, abs=1e-9)


def test_optional_solved_yield() -> None:
    request = yield_request()
    request = request.model_copy(
        update={"yield_value": None, "market_price": 95.0263, "price_kind": "DIRTY"}
    )
    result = price_bond_batch([request])
    assert result.records[0].status == "OK"
    assert result.records[0].yield_value == pytest.approx(0.10, abs=1e-7)


def test_json_and_csv_export(tmp_path) -> None:
    result = price_bond_batch([yield_request(), curve_request("CURVE-2")])
    json_path = export_batch_json(result, tmp_path / "batch.json")
    csv_path = export_batch_csv(result, tmp_path / "batch.csv")

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["total"] == 2
    assert len(payload["records"]) == 2

    with csv_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    assert rows[0]["identifier"] == "BOND-1"
    assert rows[0]["pricing_method"] == "YIELD"


def test_large_batch_deterministic_and_benchmark_sizes() -> None:
    requests = [yield_request(f"DET-{index}") for index in range(100)]
    first = price_bond_batch(requests)
    second = price_bond_batch(requests)
    first_values = [record.model_dump(exclude={"processing_time_ms"}) for record in first.records]
    second_values = [record.model_dump(exclude={"processing_time_ms"}) for record in second.records]
    assert first_values == second_values

    benchmark_requests = generate_benchmark_requests(100)
    assert len(benchmark_requests) == 100
    measurements = run_batch_benchmark((100, 200))
    assert [measurement["size"] for measurement in measurements] == [100, 200]
    assert all(measurement["successful"] == measurement["size"] for measurement in measurements)


def test_batch_yield_matches_scalar_result_exactly() -> None:
    request = yield_request("SCALAR-COMPARE", face_value=2500.0)
    batch_record = price_bond_batch([request]).records[0]
    schedule = generate_coupon_schedule(request.bond)
    cashflows = generate_cashflows(request.bond, schedule)
    scalar = price_yield(
        request.bond,
        schedule,
        cashflows,
        request.settlement_date,
        0.10,
        Compounding.PERIODIC,
        1,
        "ACT_ACT_ICMA",
    )
    assert batch_record.status == "OK"
    assert batch_record.dirty_per100 == pytest.approx(scalar.dirty_per100, abs=1e-12)
    assert batch_record.clean_per100 == pytest.approx(scalar.clean_per100, abs=1e-12)
    assert batch_record.dirty_amount == pytest.approx(scalar.dirty_amount, abs=1e-9)


def test_batch_curve_matches_scalar_curve_pricing() -> None:
    request = curve_request("CURVE-COMPARE")
    batch_record = price_bond_batch([request]).records[0]
    schedule = generate_coupon_schedule(request.bond)
    cashflows = generate_cashflows(request.bond, schedule)
    curve = ZeroCurve(
        [CurveNode(time=0.0, zero_rate=0.05), CurveNode(time=5.0, zero_rate=0.05)],
        extrapolation="FLAT_ZERO",
    )
    scalar = price_bond_with_curve(
        request.bond,
        schedule,
        cashflows,
        request.settlement_date,
        curve,
    )
    assert batch_record.status == "OK"
    assert batch_record.dirty_per100 == pytest.approx(scalar.dirty_per100, abs=1e-12)
    assert batch_record.clean_per100 == pytest.approx(scalar.clean_per100, abs=1e-12)
