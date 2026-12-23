"""Which code answers for each module: legacy, shadow or modern.

One small JSON file. Three rules keep it safe while requests are running:
- it is replaced in one step, so a reader sees the old file or the new one, never half of one;
- a damaged or missing file means legacy for every module;
- each change gets an id, so a slow `migrate` can tell that a rollback happened meanwhile.
"""
from __future__ import annotations

import fcntl
import json
import logging
import os
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from lma.approvals import state_dir

MODES = ("legacy", "shadow", "modern")
LOCK_WAIT_SECONDS = 2.0
log = logging.getLogger("lma.switches")


def switches_path() -> Path:
    return state_dir() / "routing.json"


def _read() -> dict[str, dict]:
    try:
        data = json.loads(switches_path().read_text())
        return {module: {"mode": entry["mode"], "change": entry["change"]}
                for module, entry in data.items() if entry["mode"] in MODES}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        log.error("switch file is unreadable, so every module uses legacy: %r", exc)
        return {}


def _write(entries: dict[str, dict]) -> None:
    path = switches_path()
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(entries, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


@contextmanager
def _writer_lock() -> Iterator[bool]:
    """Yield True when this process is the only writer, or False after waiting too long.

    The operating system frees the lock if its owner dies.
    """
    with (state_dir() / "routing.lock").open("w") as handle:
        deadline = time.monotonic() + LOCK_WAIT_SECONDS
        held = False
        while not held:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = True
            except BlockingIOError:
                if time.monotonic() > deadline:
                    break
                time.sleep(0.01)
        yield held


def load_switches() -> dict[str, str]:
    return {module: entry["mode"] for module, entry in _read().items()}


def change_id(module: str) -> str | None:
    return _read().get(module, {}).get("change")


def set_switch(module: str, mode: str) -> None:
    if not set_if_unchanged(module, mode, change_id(module)):
        raise RuntimeError(f"the switch for '{module}' is being changed by someone else")


def set_if_unchanged(module: str, mode: str, expected_change: str | None) -> bool:
    """Change the switch only if nobody changed it since `expected_change` was read."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    with _writer_lock() as held:
        entries = _read()
        if not held or entries.get(module, {}).get("change") != expected_change:
            return False
        entries[module] = {"mode": mode, "change": uuid.uuid4().hex}
        _write(entries)
        return True


def rollback(module: str) -> None:
    """Send a module back to legacy. No approval, no replay, and it goes ahead without the lock."""
    with _writer_lock() as held:
        if not held:
            log.error("rolling back '%s' without the writer lock", module)
        entries = _read()
        entries[module] = {"mode": "legacy", "change": uuid.uuid4().hex}
        _write(entries)
