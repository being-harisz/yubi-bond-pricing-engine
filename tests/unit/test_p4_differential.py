"""P4 differential harness unit and smoke tests."""

from bond_engine.validation.differential import run_differential


def test_p4_differential_small_smoke(tmp_path) -> None:
    report = run_differential(count=100, seed=42, out_dir=tmp_path)
    assert report["bonds_generated"] == 100
    assert report["schedule"]["matches"] + report["schedule"]["mismatches"] == 100
    assert report["pricing"]["compared"] >= 0
    assert report["row_numbering"]["row_number"].startswith("1-based")
    assert all(
        "row_number" in item and "generator_index" in item
        for item in report["schedule"]["mismatch_details"]
    )
    assert all(
        "row_number" in item and "generator_index" in item for item in report["mismatch_details"]
    )
    assert (tmp_path / "differential_report.json").is_file()
    assert (tmp_path / "differential_report.txt").is_file()
