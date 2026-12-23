"""Spec approval state in SQLite: who approved which version of a spec, and when.

This is a record, not access control. There is no login, and anyone who can run the CLI or write
to the database file can add an approval under any name.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from lma.extract.base import ROOT, SPEC_DIR

STATUSES = ("draft", "approved", "rejected")


class NotApproved(Exception):
    pass


def state_dir() -> Path:
    path = Path(os.environ.get("LMA_STATE_DIR", ROOT / "state"))
    path.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(state_dir() / "approvals.db")
    con.execute("CREATE TABLE IF NOT EXISTS spec_log (id INTEGER PRIMARY KEY, module TEXT, "
                "status TEXT, reviewer TEXT, spec_sha256 TEXT, note TEXT, changed_at TEXT)")
    try:
        with con:   # commits, or rolls back on an error
            yield con
    finally:
        con.close()


def spec_path(module: str) -> Path:
    return SPEC_DIR / f"{module}.md"


def spec_hash(module: str) -> str | None:
    path = spec_path(module)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def set_status(module: str, status: str, reviewer: str, note: str = "") -> None:
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    if not reviewer.strip():
        raise ValueError("a reviewer name is required")
    digest = spec_hash(module)
    if digest is None:
        raise FileNotFoundError(f"no reviewed spec at {spec_path(module)}")
    with _db() as con:
        con.execute("INSERT INTO spec_log (module, status, reviewer, spec_sha256, note, changed_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (module, status, reviewer.strip(), digest, note,
                     datetime.now(UTC).isoformat(timespec="seconds")))


def clear() -> None:
    """Forget every decision. Only the control panel uses this, on its own temporary store."""
    with _db() as con:
        con.execute("DELETE FROM spec_log")


def get_status(module: str) -> dict:
    """Latest status. An approval is void if the spec file changed afterwards."""
    with _db() as con:
        row = con.execute("SELECT status, reviewer, spec_sha256, changed_at FROM spec_log "
                          "WHERE module = ? ORDER BY id DESC LIMIT 1", (module,)).fetchone()
    if row is None:
        return {"module": module, "status": "draft", "reviewer": None, "changed_at": None}
    status, reviewer, digest, changed_at = row
    if status == "approved" and digest != spec_hash(module):
        status = "draft"   # spec edited after approval, so it needs a new review
    return {"module": module, "status": status, "reviewer": reviewer, "changed_at": changed_at}


def require_approved(module: str) -> dict:
    info = get_status(module)
    if info["status"] != "approved":
        raise NotApproved(f"spec for '{module}' is '{info['status']}', not approved. "
                          f"Review specs/{module}.md, then run: "
                          f"python -m lma approve {module} --by <your name>")
    return info
