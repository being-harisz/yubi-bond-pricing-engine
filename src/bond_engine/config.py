"""Explicit loading and echoing of configuration defaults."""

from pathlib import Path
from typing import Any

import yaml


def load_defaults(path: Path | str = "config/defaults.yaml") -> dict[str, Any]:
    """Load defaults; an absent or unreadable file is an error, never a silent fallback."""
    config_path = Path(path)
    if not config_path.is_file():
        raise FileNotFoundError(f"Defaults config not found: {config_path}")
    with config_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError("defaults.yaml must contain a mapping")
    return data
