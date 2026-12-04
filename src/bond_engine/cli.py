"""Command-line entry point for P0 and later phases."""

from __future__ import annotations

import argparse


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser."""
    parser = argparse.ArgumentParser(prog="bond_engine")
    parser.add_argument(
        "command",
        choices=("demo", "price", "solve", "curve", "elasticity", "validate", "bench"),
    )
    return parser


def main() -> None:
    """Run the requested command."""
    args = build_parser().parse_args()
    if args.command == "demo":
        print("Bond engine P0 scaffold: QuantLib and package imports OK")


if __name__ == "__main__":
    main()
