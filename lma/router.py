"""Strangler router: per-module switch between legacy and modern code."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from lma import adapters, approvals
from lma.harness import diff_fields

MODES = ("legacy", "shadow", "modern")
log = logging.getLogger("lma.router")


def switches_path() -> Path:
    return approvals.state_dir() / "routing.json"


def load_switches() -> dict[str, str]:
    path = switches_path()
    return json.loads(path.read_text()) if path.exists() else {}


def set_switch(module: str, mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    switches = load_switches()
    switches[module] = mode
    switches_path().write_text(json.dumps(switches, indent=2, sort_keys=True) + "\n")


class Router:
    """legacy: old code only. shadow: run both, return legacy, log differences.
    modern: new code only. Modules without a modern version always go to legacy."""

    def __init__(self, switches: dict[str, str] | None = None,
                 legacy: dict[str, adapters.Impl] | None = None,
                 modern: dict[str, adapters.Impl] | None = None,
                 shadow_log: Path | None = None) -> None:
        self.switches = switches if switches is not None else load_switches()
        self.legacy = legacy if legacy is not None else adapters.LEGACY
        self.modern = modern if modern is not None else adapters.MODERN
        self.shadow_log = shadow_log
        self.differences: list[dict] = []

    def mode(self, module: str) -> str:
        return self.switches.get(module, "legacy") if module in self.modern else "legacy"

    def handle(self, module: str, order: dict) -> dict:
        if module not in self.legacy:
            raise KeyError(f"unknown module '{module}'")
        mode = self.mode(module)
        if mode == "modern":
            return self.modern[module](order)
        result = self.legacy[module](order)
        if mode == "shadow":
            self._shadow(module, order, result)
        return result

    def _shadow(self, module: str, order: dict, legacy_result: dict) -> None:
        try:
            modern_result = self.modern[module](order)
            fields = diff_fields(legacy_result, modern_result)
        except Exception as exc:  # the shadow call must never break the live request
            modern_result, fields = {"error": repr(exc)}, ["<exception>"]
        if not fields:
            return
        entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "module": module, "id": order.get("id"), "fields": fields,
                 "input": order, "legacy": legacy_result, "modern": modern_result}
        self.differences.append(entry)
        log.warning("shadow difference module=%s order=%s fields=%s", module, order.get("id"), fields)
        if self.shadow_log is not None:
            with self.shadow_log.open("a") as fh:
                fh.write(json.dumps(entry, sort_keys=True) + "\n")
