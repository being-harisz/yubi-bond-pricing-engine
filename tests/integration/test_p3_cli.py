"""P3 CLI integration tests."""

import json

from bond_engine.cli import (
    _demo_command,
    _price_command,
    build_parser,
)


def test_cli_parser_and_price_command(tmp_path, capsys) -> None:
    bond_path = tmp_path / "gold.json"
    bond_path.write_text(
        json.dumps(
            {
                "bond_id": "CLI-GOLD",
                "dated_date": "2026-01-15",
                "maturity_date": "2029-01-15",
                "coupon_frequency": 1,
                "coupon_rate": 0.08,
                "face_value": 1000.0,
                "redemption_per100": 100.0,
                "day_count": "ACT_ACT_ICMA",
                "business_day_convention": "UNADJUSTED",
                "calendar_id": "WEEKENDS_ONLY",
                "eom": False,
                "date_generation": "BACKWARD",
            }
        ),
        encoding="utf-8",
    )

    parser = build_parser()
    args = parser.parse_args(
        [
            "price",
            "--bond-json",
            str(bond_path),
            "--settlement",
            "2026-01-15",
            "--yield",
            "0.10",
            "--compounding",
            "PERIODIC",
            "--frequency",
            "1",
            "--discount-day-count",
            "ACT_ACT_ICMA",
            "--trace",
        ]
    )
    _price_command(args)
    output = capsys.readouterr().out
    assert '"dirty_per100"' in output
    assert '"cash_flow_trace"' in output


def test_major_cli_subcommands_are_registered() -> None:
    parser = build_parser()
    choices = parser._subparsers._group_actions[0].choices
    assert {
        "demo",
        "price",
        "solve",
        "curve",
        "batch",
        "validate",
        "bench",
        "run",
        "elasticity",
    }.issubset(set(choices))


def test_demo_cli_smoke(capsys) -> None:
    _demo_command()
    output = capsys.readouterr().out
    assert '"status": "OK"' in output
    assert '"method": "YIELD"' in output
    assert '"risk"' in output
