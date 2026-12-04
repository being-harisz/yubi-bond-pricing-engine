"""P7 measured batch benchmark runner."""

from __future__ import annotations

import tracemalloc
from datetime import date, timedelta
from time import perf_counter_ns
from typing import Any

from bond_engine.batch.scalar import price_bond_batch
from bond_engine.models import BatchPricingRequest, CouponScheduleSpec


def generate_benchmark_requests(count: int) -> list[BatchPricingRequest]:
    """Generate deterministic synthetic yield requests for benchmark measurements."""
    if count < 0:
        raise ValueError("benchmark count must be non-negative")
    requests: list[BatchPricingRequest] = []
    for index in range(count):
        maturity_years = 1 + index % 20
        settlement = date(2026, 1, 15)
        spec = CouponScheduleSpec(
            bond_id=f"BENCH-{index}",
            dated_date=settlement,
            maturity_date=settlement + timedelta(days=365 * maturity_years),
            coupon_frequency=(1, 2, 4, 12)[index % 4],
            coupon_rate=0.02 + (index % 10) * 0.005,
            face_value=1000.0,
            redemption_per100=100.0,
            day_count="ACT_ACT_ICMA",
            business_day_convention="UNADJUSTED",
            calendar_id="WEEKENDS_ONLY",
            eom=False,
        )
        requests.append(
            BatchPricingRequest(
                request_id=f"BENCH-{index}",
                bond=spec,
                settlement_date=settlement,
                method="YIELD",
                yield_value=0.04,
                compounding="PERIODIC",
                discount_day_count="ACT_ACT_ICMA",
            )
        )
    return requests


def run_batch_benchmark(sizes: tuple[int, ...] = (100, 200)) -> list[dict[str, Any]]:
    """Measure batch wall time, throughput, average latency and peak Python allocations."""
    measurements: list[dict[str, Any]] = []
    for count in sizes:
        requests = generate_benchmark_requests(count)
        tracemalloc.start()
        started = perf_counter_ns()
        result = price_bond_batch(requests)
        elapsed_ms = (perf_counter_ns() - started) / 1e6
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        sequential_started = perf_counter_ns()
        for request in requests:
            price_bond_batch([request])
        sequential_ms = (perf_counter_ns() - sequential_started) / 1e6

        seconds = elapsed_ms / 1000.0
        measurements.append(
            {
                "size": count,
                "successful": result.successful,
                "failed": result.failed,
                "elapsed_ms": elapsed_ms,
                "sequential_elapsed_ms": sequential_ms,
                "batch_vs_sequential_speedup": (
                    sequential_ms / elapsed_ms if elapsed_ms > 0 else 0.0
                ),
                "throughput_bonds_per_second": count / seconds if seconds > 0 else 0.0,
                "average_latency_ms": elapsed_ms / count if count else 0.0,
                "peak_traced_bytes": peak_bytes,
                "peak_traced_mb": peak_bytes / (1024 * 1024),
            }
        )
    return measurements
