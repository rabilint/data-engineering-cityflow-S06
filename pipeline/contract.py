"""Contract loader for CityFlow data quality rules."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


DEFAULT_CONTRACT_PATH = Path(__file__).resolve().parent.parent / "contracts" / "cityflow_v1.json"


def load_contract(path: Path | None = None) -> dict[str, Any]:
    """Load the CityFlow quality contract JSON."""
    target = path or DEFAULT_CONTRACT_PATH
    return json.loads(target.read_text(encoding="utf-8"))
