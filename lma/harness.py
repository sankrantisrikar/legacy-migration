"""Golden-master harness: replay recorded transactions through old and new code."""
from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from lma import adapters, recorder
from lma.modern import service

Validator = Callable[[dict], list[str]]


@dataclass
class Report:
    total_transactions: int = 0
    compared: dict[str, int] = field(default_factory=dict)
    matches: dict[str, int] = field(default_factory=dict)
    skipped: dict[str, int] = field(default_factory=dict)
    mismatches: list[dict] = field(default_factory=list)
    rejections: list[dict] = field(default_factory=list)
    legacy_drift: int = 0

    @property
    def ok(self) -> bool:
        return self.total_transactions > 0 and not self.mismatches and self.legacy_drift == 0

    def mismatched_ids(self, module: str | None = None) -> set[str]:
        return {m["id"] for m in self.mismatches if module in (None, m["module"])}

    def summary(self) -> str:
        out = [f"transactions in golden master: {self.total_transactions}",
               f"legacy re-run differs from recording: {self.legacy_drift}"]
        for mod in self.compared:
            bad = self.compared[mod] - self.matches[mod]
            out.append(f"{mod}: compared={self.compared[mod]} matches={self.matches[mod]} "
                       f"mismatches={bad} skipped_rejected_orders={self.skipped[mod]}")
        for rejected in self.rejections:
            out.append(f"rejected by old and new code: {rejected['id']} ({'; '.join(rejected['reasons'])})")
        return "\n".join(out)


def diff_fields(old, new, path: str = "") -> list[str]:
    """Return the paths of every field that differs between two results."""
    if isinstance(old, dict) and isinstance(new, dict):
        out: list[str] = []
        for key in sorted(set(old) | set(new)):
            out += diff_fields(old.get(key), new.get(key), f"{path}.{key}" if path else key)
        return out
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        out = []
        for i, (a, b) in enumerate(zip(old, new, strict=True)):
            out += diff_fields(a, b, f"{path}[{i}]")
        return out
    return [] if old == new else [path]


def run_safely(impl: Callable, order: dict):
    """New code that raises is a mismatch to report, not a reason to stop the replay."""
    try:
        return impl(order)
    except Exception as exc:
        return {"error": repr(exc)}


def replay_each(records: list[dict], impls: dict[str, adapters.Impl], report: Report,
                validate: Validator = service.validate) -> Iterator[str]:
    """Compare one order at a time, add to `report`, and yield "match", "mismatch" or "rejected"."""
    report.total_transactions = len(records)
    for mod in ("validation", *impls):
        report.compared[mod] = report.matches[mod] = report.skipped[mod] = 0
    # The legacy code must still reproduce its own recording.
    rerun = recorder.run_legacy([r["input"] for r in records])
    report.legacy_drift = sum(1 for a, b in zip(rerun, records, strict=True) if a["output"] != b["output"])
    for rec in records:
        before = len(report.mismatches)
        rejected = rec["output"]["status"] == "REJECTED"
        _compare_validation(rec, rejected, validate, report)
        for mod, impl in impls.items():
            if rejected:   # legacy stopped before this module ran, so there is nothing to compare
                report.skipped[mod] += 1
                continue
            _compare(rec["input"], mod, rec["output"][mod], run_safely(impl, rec["input"]), report)
        if len(report.mismatches) > before:
            yield "mismatch"
        else:
            yield "rejected" if rejected else "match"


def _compare_validation(rec: dict, rejected: bool, validate: Validator, report: Report) -> None:
    reasons = run_safely(validate, rec["input"])
    crashed = isinstance(reasons, dict)
    new = reasons if crashed else {"accepted": not reasons}
    _compare(rec["input"], "validation", {"accepted": not rejected}, new, report)
    if rejected and reasons and not crashed:
        report.rejections.append({"id": rec["input"]["id"], "reasons": reasons, "input": rec["input"]})


def _compare(order: dict, module: str, old: dict, new: dict, report: Report) -> None:
    report.compared[module] += 1
    fields = diff_fields(old, new)
    if fields:
        report.mismatches.append({"id": order["id"], "module": module, "fields": fields,
                                  "input": order, "legacy": old, "modern": new})
    else:
        report.matches[module] += 1


def replay(records: list[dict], impls: dict[str, adapters.Impl] | None = None,
           validate: Validator = service.validate) -> Report:
    """Compare each recorded legacy output with the new implementation, per module."""
    report = Report()
    for _ in replay_each(records, impls if impls is not None else adapters.MODERN, report, validate):
        pass
    return report


def write_mismatches(report: Report, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        for m in report.mismatches:
            fh.write(json.dumps(m, sort_keys=True) + "\n")
