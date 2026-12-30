"""Load supplier data from JSON or CSV. Standard library only."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .core import Supplier


def load_input(path) -> tuple:
    """Return (meta: dict, suppliers: list[Supplier]).

    JSON: either ``{"meta": {...}, "suppliers": [...]}`` or a bare list.
    CSV: one supplier per row, header names = Supplier fields; list fields
    (certifications / sources / verified_fields) are ``;``-separated.
    Optional CSV meta can be passed on the CLI instead.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"input file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".json":
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            meta, rows = {}, raw
        elif isinstance(raw, dict):
            meta, rows = raw.get("meta", {}) or {}, raw.get("suppliers", [])
        else:
            raise ValueError("JSON input must be a list or an object with 'suppliers'")
    elif suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as fh:
            rows = [dict(r) for r in csv.DictReader(fh)]
        meta = {}
    else:
        raise ValueError(f"unsupported input type '{suffix}' (use .json or .csv)")
    if not rows:
        raise ValueError("no suppliers found in input")
    return meta, [Supplier.from_dict(r, i) for i, r in enumerate(rows)]
