"""Runs orders through the legacy app and stores inputs and outputs as JSONL."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from legacy import ordmgr
from lma.adapters import LEGACY_LOCK

GOLDEN_PATH = Path(__file__).resolve().parent.parent / "data" / "golden_master.jsonl"


def run_legacy(orders: list[dict]) -> list[dict]:
    """Replay orders in sequence through a freshly initialised legacy app."""
    records = []
    with LEGACY_LOCK:
        ordmgr.init_all()
        for order in orders:
            output = copy.deepcopy(ordmgr.process_order(copy.deepcopy(order)))
            records.append({"input": order, "output": output})
    return records


def record(orders: list[dict], path: Path = GOLDEN_PATH) -> int:
    records = run_legacy(orders)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        for rec in records:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
    return len(records)


def load(path: Path = GOLDEN_PATH) -> list[dict]:
    with path.open() as fh:
        return [json.loads(line) for line in fh if line.strip()]
