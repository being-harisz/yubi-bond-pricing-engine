"""P4 validation CLI integration test."""

from bond_engine.cli import _validate_command, build_parser


def test_p4_validate_cli(tmp_path) -> None:
    parser = build_parser()
    args = parser.parse_args(
        ["validate", "--count", "100", "--seed", "42", "--out-dir", str(tmp_path)]
    )
    status = _validate_command(args)
    assert status in (0, 1)
    assert (tmp_path / "differential_report.json").is_file()
    assert (tmp_path / "differential_report.txt").is_file()
