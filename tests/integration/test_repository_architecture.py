"""P9/P10 repository-layout integration checks."""

from pathlib import Path


def test_mandatory_repository_entries_exist() -> None:
    root = Path(__file__).resolve().parents[2]
    for entry in ("README.md", "SUBMISSION.md", "Dockerfile", "src", "tests"):
        assert (root / entry).exists(), f"missing mandatory repository entry: {entry}"


def test_production_and_test_python_boundaries() -> None:
    root = Path(__file__).resolve().parents[2]
    production_python = list((root / "src").rglob("*.py"))
    test_python = list((root / "tests").rglob("*.py"))
    root_python = [path for path in root.glob("*.py") if path.is_file()]
    misplaced_production_python = [
        path
        for path in root.rglob("*.py")
        if path.is_file()
        and not path.is_relative_to(root / "src")
        and not path.is_relative_to(root / "tests")
        and ".git" not in path.parts
    ]

    assert production_python
    assert test_python
    assert not root_python
    assert not misplaced_production_python
    assert all(path.is_relative_to(root / "src") for path in production_python)
    assert all(path.is_relative_to(root / "tests") for path in test_python)
