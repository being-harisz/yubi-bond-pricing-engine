"""Command-line entry point for P0 through P9."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from bond_engine.models import CouponScheduleSpec
from bond_engine.pricing.cashflows import generate_cashflows
from bond_engine.pricing.yield_pricer import price_yield
from bond_engine.schedule.generator import generate_coupon_schedule


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser without implementing future solver or curve commands."""
    parser = argparse.ArgumentParser(prog="bond_engine")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("demo", help="Run the P0/P1/P2/P3 demo")

    price = subparsers.add_parser("price", help="Price a fixed-rate bond at an explicit yield")
    price.add_argument(
        "--bond-json", required=True, help="Path to a CouponScheduleSpec JSON object"
    )
    price.add_argument("--settlement", required=True, help="Settlement date in YYYY-MM-DD")
    price.add_argument("--yield", dest="yield_value", required=True, type=float)
    price.add_argument(
        "--compounding", choices=("PERIODIC", "CONTINUOUS", "SIMPLE"), default="PERIODIC"
    )
    price.add_argument("--frequency", type=int, default=None)
    price.add_argument("--discount-day-count", default=None)
    price.add_argument("--trace", action="store_true")

    solve = subparsers.add_parser("solve", help="Solve yield-to-maturity for a market price")
    solve.add_argument(
        "--bond-json", required=True, help="Path to a CouponScheduleSpec JSON object"
    )
    solve.add_argument("--settlement", required=True, help="Settlement date in YYYY-MM-DD")
    solve.add_argument("--market-price", required=True, type=float)
    solve.add_argument("--price-kind", choices=("CLEAN", "DIRTY"), default="CLEAN")
    solve.add_argument(
        "--compounding", choices=("PERIODIC", "CONTINUOUS", "SIMPLE"), default="PERIODIC"
    )
    solve.add_argument("--frequency", type=int, default=None)
    solve.add_argument("--discount-day-count", default=None)
    solve.add_argument("--tolerance", type=float, default=1e-12)
    solve.add_argument("--max-iterations", type=int, default=100)
    curve = subparsers.add_parser("curve", help="Price a fixed-rate bond with a zero curve")
    curve.add_argument("--bond-json", required=True)
    curve.add_argument("--curve-json", required=True)
    curve.add_argument("--settlement", required=True)
    curve.add_argument("--trace", action="store_true")
    batch = subparsers.add_parser("batch", help="Price a JSON list of batch requests")
    batch.add_argument("--input", required=True, help="Batch request JSON file")
    batch.add_argument("--json-output", default=None)
    batch.add_argument("--csv-output", default=None)
    validate = subparsers.add_parser("validate", help="Run P4 QuantLib differential validation")
    validate.add_argument("--count", type=int, default=5000)
    validate.add_argument("--seed", type=int, default=42)
    validate.add_argument("--out-dir", default="out")
    bench = subparsers.add_parser("bench", help="Run P7 batch benchmarks")
    bench.add_argument("--sizes", nargs="+", type=int, default=[100, 200])
    bench.add_argument("--json-output", default=None)
    run = subparsers.add_parser("run", help="Run a unified P9 JSON pricing workflow")
    run.add_argument("--input", required=True, help="Unified pricing workflow JSON file")
    run.add_argument("--json-output", default=None)
    subparsers.add_parser("elasticity", help="P8 elasticity and scenario APIs")
    return parser


def _price_command(args: argparse.Namespace) -> None:
    payload = json.loads(Path(args.bond_json).read_text(encoding="utf-8-sig"))
    spec = CouponScheduleSpec.model_validate(payload)
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)

    from datetime import date

    settlement = date.fromisoformat(args.settlement)
    discount_day_count = args.discount_day_count or spec.day_count
    frequency = args.frequency
    if args.compounding == "PERIODIC" and frequency is None:
        frequency = spec.coupon_frequency

    result = price_yield(
        spec,
        schedule,
        cashflows,
        settlement,
        args.yield_value,
        args.compounding,
        frequency,
        discount_day_count,
        trace=args.trace,
    )
    print(result.model_dump_json(indent=2))


def _solve_command(args: argparse.Namespace) -> None:
    payload = json.loads(Path(args.bond_json).read_text(encoding="utf-8-sig"))
    spec = CouponScheduleSpec.model_validate(payload)
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)

    from datetime import date

    from bond_engine.pricing.yield_solver import solve_ytm

    settlement = date.fromisoformat(args.settlement)
    discount_day_count = args.discount_day_count or spec.day_count
    frequency = args.frequency
    if args.compounding == "PERIODIC" and frequency is None:
        frequency = spec.coupon_frequency or 1

    result = solve_ytm(
        spec,
        schedule,
        cashflows,
        settlement,
        args.market_price,
        args.price_kind,
        args.compounding,
        frequency,
        discount_day_count,
        tolerance=args.tolerance,
        max_iterations=args.max_iterations,
    )
    print(result.model_dump_json(indent=2))


def _curve_command(args: argparse.Namespace) -> None:
    from datetime import date

    from bond_engine.pricing.curve import ZeroCurve
    from bond_engine.pricing.curve_pricer import price_bond_with_curve

    bond_payload = json.loads(Path(args.bond_json).read_text(encoding="utf-8-sig"))
    curve_payload = json.loads(Path(args.curve_json).read_text(encoding="utf-8-sig"))
    spec = CouponScheduleSpec.model_validate(bond_payload)
    schedule = generate_coupon_schedule(spec)
    cashflows = generate_cashflows(spec, schedule)

    curve_payload = dict(curve_payload)
    if "as_of_date" in curve_payload:
        curve_payload["as_of_date"] = date.fromisoformat(curve_payload["as_of_date"])
    normalized_nodes = []
    for node in curve_payload.pop("nodes", curve_payload.pop("pillars", [])):
        if isinstance(node, dict) and "maturity_date" in node:
            node = dict(node)
            node["maturity_date"] = date.fromisoformat(node["maturity_date"])
        normalized_nodes.append(node)

    curve = ZeroCurve(
        normalized_nodes,
        interpolation=curve_payload.pop("interpolation", "LOG_LINEAR_DF"),
        extrapolation=curve_payload.pop("extrapolation", "ERROR"),
        compounding=curve_payload.pop("compounding", "CONTINUOUS"),
        frequency=curve_payload.pop("frequency", None),
        as_of_date=curve_payload.pop("as_of_date", None),
    )
    result = price_bond_with_curve(
        spec,
        schedule,
        cashflows,
        date.fromisoformat(args.settlement),
        curve,
        trace=args.trace,
    )
    print(result.model_dump_json(indent=2))


def _batch_command(args: argparse.Namespace) -> None:
    from bond_engine.batch.exports import export_batch_csv, export_batch_json
    from bond_engine.batch.scalar import price_bond_batch

    payload = json.loads(Path(args.input).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, list):
        raise SystemExit("batch input must be a JSON array")
    result = price_bond_batch(payload)
    if args.json_output:
        export_batch_json(result, args.json_output)
    if args.csv_output:
        export_batch_csv(result, args.csv_output)
    print(result.model_dump_json(indent=2))


def _bench_command(args: argparse.Namespace) -> None:
    import json

    from bond_engine.benchmark.runner import run_batch_benchmark

    measurements = run_batch_benchmark(tuple(args.sizes))
    if args.json_output:
        output = Path(args.json_output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(measurements, indent=2), encoding="utf-8")
    print(json.dumps(measurements, indent=2))


def _run_command(args: argparse.Namespace) -> None:
    from bond_engine.application import run_pricing_workflow_json

    result = run_pricing_workflow_json(Path(args.input))
    text = result.model_dump_json(indent=2)
    if args.json_output:
        output = Path(args.json_output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    print(text)


def _demo_command() -> None:
    from datetime import date

    from bond_engine.application import run_pricing_workflow

    spec = CouponScheduleSpec(
        bond_id="P9-DEMO",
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
    result = run_pricing_workflow(
        {
            "bond": spec.model_dump(mode="json"),
            "settlement_date": "2026-01-15",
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
    print(result.model_dump_json(indent=2))


def _validate_command(args: argparse.Namespace) -> int:
    from bond_engine.validation.differential import run_differential

    report = run_differential(args.count, args.seed, args.out_dir)
    schedule = report["schedule"]
    pricing = report["pricing"]
    print(
        f"P4 validation: generated={report['bonds_generated']} "
        f"schedule_matches={schedule['matches']} "
        f"schedule_mismatches={schedule['mismatches']} "
        f"schedule_unexplained={schedule['unexplained_mismatches']} "
        f"pricing_compared={pricing['compared']} "
        f"pricing_matches={pricing['matches']} "
        f"pricing_outside={pricing['outside_tolerance']} "
        f"pricing_unexplained={pricing['unexplained_mismatches']} "
        f"unsupported={pricing['unsupported']}"
    )
    has_unexplained = (
        schedule["unexplained_mismatches"] > 0 or pricing["unexplained_mismatches"] > 0
    )
    return 1 if has_unexplained else 0


def main() -> None:
    """Run the selected command."""
    args = build_parser().parse_args()
    if args.command == "demo":
        _demo_command()
    elif args.command == "price":
        _price_command(args)
    elif args.command == "solve":
        _solve_command(args)
    elif args.command == "curve":
        _curve_command(args)
    elif args.command == "batch":
        _batch_command(args)
    elif args.command == "bench":
        _bench_command(args)
    elif args.command == "run":
        _run_command(args)
    elif args.command == "validate":
        raise SystemExit(_validate_command(args))
    else:
        print(f"{args.command}: reserved for a later phase")


if __name__ == "__main__":
    main()
