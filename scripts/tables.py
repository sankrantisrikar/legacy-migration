"""Writes the result tables in README.md and docs/benchmarks.md from results/*.json.

  python -m scripts.tables           rewrite them
  python -m scripts.tables --check   fail if a table does not match its result file
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCUMENTS = ("README.md", "docs/benchmarks.md")


def load(name: str) -> dict:
    return json.loads((ROOT / "results" / f"{name}.json").read_text())


def table(head: list[str], rows: list[list]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def agreement() -> str:
    replay, generated = load("replay"), load("generated")
    rows = [["Recorded (seed 42)", replay["recorded"], len(replay["rejected_by_both"]),
             replay["compared"]["pricing"],
             sum(replay["compared"][m] - replay["matches"][m] for m in replay["compared"])]]
    for item in generated["sets"]:
        name = {"boundary": "Generated, aimed at the limits", "plain": "Generated, plain random"}[item["kind"]]
        rows.append([name, f"{item['generated']:,}", f"{item['rejected_by_both']:,}",
                     f"{item['compared']['pricing']:,}", sum(item["mismatches"].values())])
    return table(["Orders", "Total", "Rejected by both", "Priced and compared", "Differences"], rows)


def mutation() -> str:
    data = load("mutation")
    names = {"recording": "Recording (baseline)", "plain": "Plain random orders",
             "boundary": "Orders aimed at the limits"}
    rows = []
    for item in data["sets"]:
        low, high = min(item["caught"]), max(item["caught"])
        caught = str(low) if low == high else f"{low} to {high}"
        rows.append([names[item["set"]], f"{item['orders']:,}", f"{caught} of {data['mutants']}", len(item["caught"])])
    return table(["Orders used for the comparison", "Orders", "Code changes caught", "Seeds"], rows)


def edges() -> str:
    boundary, plain = (item["edges_hit"] for item in load("generated")["sets"])
    return table(["Orders that land on a limit", "Aimed at the limits", "Plain random"],
                 [[name, f"{count:,}", f"{plain.get(name, 0):,}"] for name, count in boundary.items()])


def wrong_rules() -> str:
    return table(["Rule", "Wrong version", "Orders changed"],
                 [[w["rule"], w["title"], w["orders_changed"]] for w in load("replay")["wrong_rules"]])


def survivors() -> str:
    return table(["Change that was not caught", "Why"],
                 [[f"`{s['mutant']}`", s["why"]] for s in load("mutation")["survivors"]])


def router() -> str:
    def cell(value: dict) -> str:
        return f"{value['median']:,.0f} ({value['min']:,.0f} to {value['max']:,.0f})"
    return table(["Router mode", "Median, µs", "99th percentile, µs"],
                 [[r["case"], cell(r["p50_us"]), cell(r["p99_us"])] for r in load("timing")["router"]])


def rollback() -> str:
    d = load("timing")["rollback_drills"]
    return table(["Rollback drills", "Result"], [
        ["Drills, requests, threads", f"{d['drills']}, {d['requests']:,}, {d['threads']}"],
        ["Answered by new code / old code", f"{d['served_by_modern']:,} / {d['served_by_legacy']:,}"],
        ["Wrong or failed answers", d["wrong_or_failed"]],
        ["Requests that overlapped a rollback", f"{d['in_flight_during_rollback']:,}"],
        ["Began after the rollback returned", f"{d['started_after_rollback']:,}"],
        ["Of those, answered by the new code", d["started_after_rollback_served_by_modern"]],
        ["Time for the rollback call, median and maximum",
         f"{d['rollback_ms']['median']:.2f} ms, {d['rollback_ms']['max']:.2f} ms"]])


def environment() -> str:
    e = load("timing")["environment"]
    load_text = ", ".join(str(x) for x in e["load_average"])
    return (f"Measured {e['date'][:10]} at commit `{e['commit']}` on {e['chip']}, {e['cores']} cores, "
            f"{e['system'].split('-arm64')[0]}, Python {e['python']}. Load average {load_text}: the computer was "
            "shared with other work, so treat the times as approximate.")


TABLES = {f.__name__: f for f in (agreement, mutation, edges, wrong_rules, survivors, router, rollback, environment)}


def main() -> int:
    stale = []
    for name in DOCUMENTS:
        path = ROOT / name
        old = path.read_text()
        new = re.sub(r"(<!-- table:(\w+) -->\n).*?(\n<!-- end -->)",
                     lambda m: m[1] + TABLES[m[2]]() + m[3], old, flags=re.DOTALL)
        if new != old:
            stale.append(name)
            if "--check" not in sys.argv:
                path.write_text(new)
    print(f"{'out of date' if '--check' in sys.argv else 'updated'}: {', '.join(stale) or 'none'}")
    return 1 if stale and "--check" in sys.argv else 0


if __name__ == "__main__":
    sys.exit(main())
