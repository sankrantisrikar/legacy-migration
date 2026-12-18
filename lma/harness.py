"""Golden-master harness: replay recorded transactions through old and new code."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from lma import adapters, recorder


@dataclass
class Report:
    total_transactions: int = 0
    compared: dict[str, int] = field(default_factory=dict)
    matches: dict[str, int] = field(default_factory=dict)
    skipped: dict[str, int] = field(default_factory=dict)
    mismatches: list[dict] = field(default_factory=list)
    legacy_drift: int = 0

    @property
    def ok(self) -> bool:
        return not self.mismatches and self.legacy_drift == 0

    def mismatched_ids(self, module: str | None = None) -> set[str]:
        return {m["id"] for m in self.mismatches if module in (None, m["module"])}

    def summary(self) -> str:
        out = [f"transactions in golden master: {self.total_transactions}",
               f"legacy re-run differs from recording: {self.legacy_drift}"]
        for mod in self.compared:
            bad = self.compared[mod] - self.matches[mod]
            out.append(f"{mod}: compared={self.compared[mod]} matches={self.matches[mod]} "
                       f"mismatches={bad} skipped_rejected_orders={self.skipped[mod]}")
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
        for i, (a, b) in enumerate(zip(old, new)):
            out += diff_fields(a, b, f"{path}[{i}]")
        return out
    return [] if old == new else [path]


def replay(records: list[dict], impls: dict[str, adapters.Impl] | None = None) -> Report:
    """Compare each recorded legacy output with the new implementation, per module."""
    impls = impls if impls is not None else adapters.MODERN
    report = Report(total_transactions=len(records))
    # 1. The legacy code must still reproduce its own recording.
    rerun = recorder.run_legacy([r["input"] for r in records])
    report.legacy_drift = sum(1 for a, b in zip(rerun, records) if a["output"] != b["output"])
    # 2. The new code must reproduce the recording for each migrated module.
    for mod, impl in impls.items():
        report.compared[mod] = report.matches[mod] = report.skipped[mod] = 0
        for rec in records:
            expected = rec["output"].get(mod)
            if expected is None:          # legacy rejected the order before this module ran
                report.skipped[mod] += 1
                continue
            report.compared[mod] += 1
            actual = impl(rec["input"])
            fields = diff_fields(expected, actual)
            if fields:
                report.mismatches.append({"id": rec["input"]["id"], "module": mod,
                                          "fields": fields, "input": rec["input"],
                                          "legacy": expected, "modern": actual})
            else:
                report.matches[mod] += 1
    return report


def write_mismatches(report: Report, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        for m in report.mismatches:
            fh.write(json.dumps(m, sort_keys=True) + "\n")
