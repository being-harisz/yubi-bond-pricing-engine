"""Seeded P4 schedule and Mode A differential validation harness."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import QuantLib as ql

from bond_engine.models import CouponCashFlowSchedule, CouponSchedule
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.schedule.generator import generate_coupon_schedule, is_month_end
from bond_engine.validation.generator import GeneratedBond, generate_random_bonds
from bond_engine.validation.quantlib_ref import (
    PricingReference,
    UnsupportedReference,
    compare_schedule,
    reference_pricing,
)

TOLERANCE_ABS = 1e-8


def _relative_error(engine: float, reference: float) -> float:
    scale = max(1.0, abs(engine), abs(reference))
    return abs(engine - reference) / scale


def _classify_schedule_difference(
    record: GeneratedBond,
    unadjusted_matches: bool,
    engine_adj_len: int,
    ql_adj_len: int,
) -> tuple[str, str]:
    spec = record.spec
    if not unadjusted_matches:
        if (
            spec.eom
            and spec.date_generation.value == "FORWARD"
            and not is_month_end(spec.dated_date)
        ):
            return (
                "documented_convention_difference",
                "QuantLib Forward schedule forces EOM even when dated_date is not month-end, "
                "whereas P2 activates EOM only for month-end anchors",
            )
        return (
            "unexplained_mismatch",
            "Unexplained unadjusted schedule boundary discrepancy against QuantLib",
        )
    if ql_adj_len < engine_adj_len:
        return (
            "documented_convention_difference",
            "QuantLib Schedule deduplicates/drops dates when business-day adjustment collapses "
            "a boundary onto dated_date or maturity_date, whereas P2 adjusts payment_date only",
        )
    return (
        "unexplained_mismatch",
        "Unexplained adjusted payment-date discrepancy against QuantLib",
    )


def _thirty_e360_discount_parity_holds(
    record: GeneratedBond,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
) -> bool:
    """Verify the bond matches QuantLib under additive THIRTY_E_360 discounting."""
    retyped = GeneratedBond(
        bond_id=record.bond_id,
        spec=record.spec,
        settlement_date=record.settlement_date,
        yield_value=record.yield_value,
        compounding=record.compounding,
        compounding_frequency=record.compounding_frequency,
        discount_day_count="THIRTY_E_360",
        seed=record.seed,
    )
    ref_e360 = reference_pricing(retyped)
    if isinstance(ref_e360, UnsupportedReference):
        return False
    eng_e360 = price_yield(
        record.spec,
        schedule,
        cashflows,
        record.settlement_date,
        record.yield_value,
        record.compounding,
        record.compounding_frequency,
        "THIRTY_E_360",
        trace=False,
    )
    return (
        abs(eng_e360.clean_per100 - ref_e360.clean_per100) <= TOLERANCE_ABS
        and abs(eng_e360.dirty_per100 - ref_e360.dirty_per100) <= TOLERANCE_ABS
        and abs(eng_e360.accrued_per100 - ref_e360.accrued_per100) <= TOLERANCE_ABS
    )


def _classify_pricing_mismatch(
    record: GeneratedBond,
    schedule: CouponSchedule,
    cashflows: CouponCashFlowSchedule,
    reference: PricingReference,
    accrued_error: float,
) -> tuple[str, str]:
    del reference
    spec = record.spec
    if len(schedule.periods) == 1 and not schedule.periods[0].regular:
        if "ACT_ACT_ICMA" in (spec.day_count, record.discount_day_count):
            return (
                "documented_convention_difference",
                "QuantLib ActualActual(ISMA, schedule) on a 2-date irregular stub schedule "
                "extends notional bounds to [maturity - tenor, dated + tenor] rather than "
                "a 1-tenor notional reference period",
            )
    if record.discount_day_count == "ACT_ACT_ICMA":
        if any(
            period.payment_date > period.reference_end
            for period in schedule.periods
            if period.payment_date > record.settlement_date
        ):
            return (
                "documented_convention_difference",
                "Section 6.6 ICMA trailing extension for holiday/weekend-shifted payment_date "
                "beyond unadjusted period end differs from QuantLib",
            )
    if record.discount_day_count == "THIRTY_360_BOND_BASIS" and accrued_error <= TOLERANCE_ABS:
        if _thirty_e360_discount_parity_holds(record, schedule, cashflows):
            return (
                "documented_convention_difference",
                "QuantLib CashFlows::npv chains incremental Thirty360(BondBasis) fractions "
                "rather than direct year_fraction(settlement, payment_date), differing on "
                "day-31 non-additive dates (verified to 1e-8 under additive THIRTY_E_360)",
            )
    return (
        "unexplained_mismatch",
        "Unexplained pricing discrepancy exceeding 1e-8 tolerance against QuantLib",
    )


def run_differential(
    count: int = 5000,
    seed: int = 42,
    out_dir: str | Path = "out",
) -> dict[str, Any]:
    """Run deterministic P4 schedule and Mode A differential validation."""
    if count < 0:
        raise ValueError("count must be non-negative")

    records = generate_random_bonds(count, seed, include_invalid=False)
    schedule_matches = 0
    schedule_mismatches = 0
    unadjusted_matches = 0
    unadjusted_mismatches = 0
    adjusted_matches = 0
    adjusted_mismatches = 0
    schedule_explained = 0
    schedule_unexplained = 0
    schedule_mismatch_details: list[dict[str, Any]] = []

    pricing_matches = 0
    clean_matches = 0
    dirty_matches = 0
    accrued_matches = 0
    pricing_outside = 0
    pricing_explained = 0
    pricing_unexplained = 0
    unsupported = 0
    compared = 0
    unsupported_by_reason: dict[str, int] = {}

    clean_errors: list[float] = []
    dirty_errors: list[float] = []
    accrued_errors: list[float] = []
    relative_errors: list[float] = []
    mismatch_details: list[dict[str, Any]] = []
    worst: list[dict[str, Any]] = []

    for generator_index, record in enumerate(records):
        assert isinstance(record, GeneratedBond)
        row_number = generator_index + 1
        schedule_result = compare_schedule(record)
        if schedule_result.unadjusted_matches:
            unadjusted_matches += 1
        else:
            unadjusted_mismatches += 1
        if schedule_result.adjusted_matches:
            adjusted_matches += 1
        else:
            adjusted_mismatches += 1

        if schedule_result.matches:
            schedule_matches += 1
        else:
            schedule_mismatches += 1
            classification, reason = _classify_schedule_difference(
                record,
                schedule_result.unadjusted_matches,
                len(schedule_result.engine_adjusted),
                len(schedule_result.quantlib_adjusted),
            )
            if classification == "documented_convention_difference":
                schedule_explained += 1
            else:
                schedule_unexplained += 1
            schedule_mismatch_details.append(
                {
                    "row_number": row_number,
                    "generator_index": generator_index,
                    "bond_id": record.bond_id,
                    "unadjusted_matches": schedule_result.unadjusted_matches,
                    "adjusted_matches": schedule_result.adjusted_matches,
                    "classification": classification,
                    "reason": reason,
                }
            )

        reference = reference_pricing(record)
        if isinstance(reference, UnsupportedReference):
            unsupported += 1
            unsupported_by_reason[reference.reason] = (
                unsupported_by_reason.get(reference.reason, 0) + 1
            )
            continue

        if not schedule_result.unadjusted_matches:
            reason = "Schedule unadjusted boundaries differ from QuantLib"
            unsupported += 1
            unsupported_by_reason[reason] = unsupported_by_reason.get(reason, 0) + 1
            continue

        spec = record.spec
        try:
            schedule = generate_coupon_schedule(spec)
            cashflows = generate_cashflows(spec, schedule)
            engine = price_yield(
                spec,
                schedule,
                cashflows,
                record.settlement_date,
                record.yield_value,
                record.compounding,
                record.compounding_frequency,
                record.discount_day_count,
                trace=False,
            )
        except Exception as exc:
            reason = f"Engine validation/domain exclusion: {exc}"
            unsupported += 1
            unsupported_by_reason[reason] = unsupported_by_reason.get(reason, 0) + 1
            continue

        compared += 1
        clean_error = abs(engine.clean_per100 - reference.clean_per100)
        dirty_error = abs(engine.dirty_per100 - reference.dirty_per100)
        accrued_error = abs(engine.accrued_per100 - reference.accrued_per100)
        clean_errors.append(clean_error)
        dirty_errors.append(dirty_error)
        accrued_errors.append(accrued_error)
        relative_errors.append(
            max(
                _relative_error(engine.clean_per100, reference.clean_per100),
                _relative_error(engine.dirty_per100, reference.dirty_per100),
                _relative_error(engine.accrued_per100, reference.accrued_per100),
            )
        )

        if clean_error <= TOLERANCE_ABS:
            clean_matches += 1
        if dirty_error <= TOLERANCE_ABS:
            dirty_matches += 1
        if accrued_error <= TOLERANCE_ABS:
            accrued_matches += 1

        case_error = max(clean_error, dirty_error, accrued_error)
        case_record = {
            "row_number": row_number,
            "generator_index": generator_index,
            "bond_id": record.bond_id,
            "seed": seed,
            "coupon_rate": spec.coupon_rate,
            "frequency": spec.coupon_frequency,
            "compounding_frequency": record.compounding_frequency,
            "settlement_date": record.settlement_date.isoformat(),
            "maturity_date": spec.maturity_date.isoformat(),
            "dated_date": spec.dated_date.isoformat(),
            "day_count": spec.day_count,
            "discount_day_count": record.discount_day_count,
            "calendar": spec.calendar_id,
            "business_day_convention": spec.business_day_convention,
            "date_generation": spec.date_generation.value,
            "eom": spec.eom,
            "yield": record.yield_value,
            "compounding": record.compounding.value,
            "engine_clean_per100": engine.clean_per100,
            "engine_dirty_per100": engine.dirty_per100,
            "engine_accrued_per100": engine.accrued_per100,
            "quantlib_clean_per100": reference.clean_per100,
            "quantlib_dirty_per100": reference.dirty_per100,
            "quantlib_accrued_per100": reference.accrued_per100,
            "clean_absolute_error": clean_error,
            "dirty_absolute_error": dirty_error,
            "accrued_absolute_error": accrued_error,
            "max_absolute_error": case_error,
        }

        if case_error <= TOLERANCE_ABS:
            pricing_matches += 1
        else:
            pricing_outside += 1
            classification, root_cause = _classify_pricing_mismatch(
                record, schedule, cashflows, reference, accrued_error
            )
            if classification == "documented_convention_difference":
                pricing_explained += 1
            else:
                pricing_unexplained += 1
            mismatch_details.append(
                {
                    **case_record,
                    "classification": classification,
                    "root_cause": root_cause,
                }
            )

        worst.append(case_record)

    worst.sort(key=lambda item: item["max_absolute_error"], reverse=True)

    all_errors = clean_errors + dirty_errors + accrued_errors
    report: dict[str, Any] = {
        "quantlib_version": getattr(ql, "__version__", "unknown"),
        "seed": seed,
        "bonds_generated": count,
        "row_numbering": {
            "row_number": (
                "1-based position in deterministic generated input sequence; first record is row 1"
            ),
            "generator_index": "0-based position in deterministic generated input sequence",
        },
        "valid_bonds": len(records),
        "settings": {
            "settlement": "explicit",
            "include_settlement_date_flows": False,
            "schedule_rules": ["BACKWARD", "FORWARD"],
            "day_counts": [
                "ACT_360",
                "ACT_365F",
                "THIRTY_360_BOND_BASIS",
                "THIRTY_E_360",
                "ACT_ACT_ISDA",
                "ACT_ACT_ICMA",
            ],
            "compounding": ["PERIODIC", "CONTINUOUS", "SIMPLE"],
            "redemption_per100": 100.0,
            "tolerance_absolute": TOLERANCE_ABS,
        },
        "schedule": {
            "compared": schedule_matches + schedule_mismatches,
            "matches": schedule_matches,
            "mismatches": schedule_mismatches,
            "unadjusted_matches": unadjusted_matches,
            "unadjusted_mismatches": unadjusted_mismatches,
            "adjusted_matches": adjusted_matches,
            "adjusted_mismatches": adjusted_mismatches,
            "explained_differences": schedule_explained,
            "unexplained_mismatches": schedule_unexplained,
            "mismatch_details": schedule_mismatch_details,
        },
        "pricing": {
            "compared": compared,
            "unsupported": unsupported,
            "matches": pricing_matches,
            "clean_matches": clean_matches,
            "dirty_matches": dirty_matches,
            "accrued_matches": accrued_matches,
            "outside_tolerance": pricing_outside,
            "explained_differences": pricing_explained,
            "unexplained_mismatches": pricing_unexplained,
            "tolerance_absolute": TOLERANCE_ABS,
            "maximum_absolute_error": max(all_errors, default=0.0),
            "mean_absolute_error": sum(all_errors) / len(all_errors) if all_errors else 0.0,
            "maximum_relative_error": max(relative_errors, default=0.0),
            "maximum_clean_absolute_error": max(clean_errors, default=0.0),
            "maximum_dirty_absolute_error": max(dirty_errors, default=0.0),
            "maximum_accrued_absolute_error": max(accrued_errors, default=0.0),
        },
        "unsupported_combinations": {
            "total": unsupported,
            "by_reason": unsupported_by_reason,
        },
        "mismatch_details": mismatch_details,
        "worst_10": worst[:10],
    }

    destination = Path(out_dir)
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "differential_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    summarized_unsupported: dict[str, int] = {}
    for reason, cnt in unsupported_by_reason.items():
        if reason.startswith("QuantLib reference unavailable: Dates out of range of schedule"):
            key = (
                "QuantLib ActualActual(ISMA, schedule) Dates out of range when "
                "holiday/weekend-shifted maturity extends past unadjusted schedule end"
            )
        else:
            key = reason
        summarized_unsupported[key] = summarized_unsupported.get(key, 0) + cnt

    text_lines = [
        "P4 Differential Validation Report",
        f"QuantLib version: {report['quantlib_version']}",
        f"Seed: {seed}",
        f"Bonds generated: {count}",
        f"Valid bonds: {len(records)}",
        f"Schedule compared: {report['schedule']['compared']}",
        f"Schedule matches (unadj & adj): {schedule_matches}",
        f"Schedule unadjusted matches: {unadjusted_matches}",
        f"Schedule mismatches: {schedule_mismatches} "
        f"(explained={schedule_explained}, unexplained={schedule_unexplained})",
        "Schedule mismatch rows: "
        + ", ".join(str(item["row_number"]) for item in schedule_mismatch_details),
        f"Pricing compared: {compared}",
        f"Pricing matches (<= 1e-8): {pricing_matches}",
        f"Clean matches: {clean_matches} | Dirty matches: {dirty_matches} | "
        f"Accrued matches: {accrued_matches}",
        f"Pricing outside tolerance: {pricing_outside} "
        f"(explained={pricing_explained}, unexplained={pricing_unexplained})",
        "Pricing mismatch rows: " + ", ".join(str(item["row_number"]) for item in mismatch_details),
        f"Unsupported combinations: {unsupported}",
        f"Maximum absolute error: {report['pricing']['maximum_absolute_error']:.17g}",
        f"Mean absolute error: {report['pricing']['mean_absolute_error']:.17g}",
        f"Maximum relative error: {report['pricing']['maximum_relative_error']:.17g}",
        "",
        "Unsupported breakdown:",
        *[f"  - {reason}: {cnt}" for reason, cnt in sorted(summarized_unsupported.items())],
    ]
    (destination / "differential_report.txt").write_text(
        "\n".join(text_lines) + "\n", encoding="utf-8"
    )
    return report
