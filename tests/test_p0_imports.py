"""P0 scaffolding and reference-library import gates."""

import QuantLib as ql

import bond_engine


def test_package_import() -> None:
    assert bond_engine.__version__ == "0.1.0"


def test_quantlib_import() -> None:
    assert ql.__version__ == "1.44"
