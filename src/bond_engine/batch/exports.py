"""P7 JSON and CSV batch export helpers."""

from __future__ import annotations

import csv
from pathlib import Path

from bond_engine.models import BatchPricingResult


def export_batch_json(result: BatchPricingResult, destination: str | Path) -> Path:
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return path


def export_batch_csv(result: BatchPricingResult, destination: str | Path) -> Path:
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "identifier",
        "index",
        "status",
        "pricing_method",
        "clean_per100",
        "dirty_per100",
        "accrued_per100",
        "clean_amount",
        "dirty_amount",
        "accrued_amount",
        "yield_value",
        "compounding",
        "frequency",
        "discount_day_count",
        "processing_time_ms",
        "error_code",
        "error_field",
        "error_message",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for record in result.records:
            row = record.model_dump()
            error = row.pop("error", None)
            row.pop("risk", None)
            row["error_code"] = error["code"] if error else ""
            row["error_field"] = error["field"] if error else ""
            row["error_message"] = error["message"] if error else ""
            writer.writerow({field: row.get(field, "") for field in fields})
    return path
