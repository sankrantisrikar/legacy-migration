"""Writes the committed result files.  python -m lma.evidence [replay] [generated] [mutation] [timing]

replay, generated and mutation give the same file on every machine, so CI reruns them and fails on
any change. timing depends on the machine and is only rerun by hand.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from math import comb
from pathlib import Path
from statistics import median

from lma import drill, explain, generated, harness, mutation, recorder, switches, variants, whatif
from lma.adapters import LEGACY, MODERN
from lma.harness import diff_fields
from lma.router import Router

RESULTS = Path(__file__).resolve().parent.parent / "results"
SEEDS = (1, 2, 3, 4, 5)
COMPARE_COUNT = 50_000
MUTATION_SIZES = (600, 5_000)
# Read by hand after the first run. Anything that survives and is not listed here is unexplained.
SURVIVOR_NOTES = {
    "rate - promos[promo]": "unreachable: rules never stack a promo with a volume discount (PRC-2)",
    "''  ->  'X'": "no effect: 'X' is not a promo code either",
    "'VAL-": "reason text: legacy records no reason to compare with. A unit test checks the wording",
    "' has quantity '": "reason text: legacy records no reason to compare with. A unit test checks the wording",
    "validation.py:12: 1  ->  2": "line number in the reason text. A unit test checks it",
}


def write(name: str, data: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(data, indent=1) + "\n")
    print(f"wrote results/{name}.json")


def run_replay() -> None:
    records = recorder.load()
    clean = harness.replay(records)
    wrong_rules = []
    for name, wrong in whatif.WRONG_RULES.items():
        code = whatif.build_wrong(name)
        report = harness.replay(records, code.impls, code.validate)
        groups = explain.group_by_rule(report.mismatches)
        wrong_rules.append({"name": name, "rule": wrong.rule, "title": wrong.title, "module": wrong.module,
                            "orders_changed": len(report.mismatched_ids()), "caught": not report.ok,
                            "explained_as": {group["rule"]: len(group["orders"]) for group in groups}})
    write("replay", {"recorded": clean.total_transactions, "compared": clean.compared, "matches": clean.matches,
                     "rejected_by_both": [{"id": r["id"], "reasons": r["reasons"]} for r in clean.rejections],
                     "legacy_drift": clean.legacy_drift, "wrong_rules": wrong_rules})


def run_generated() -> None:
    code = variants.build()
    write("generated", {"sets": [generated.compare(kind, 1, COMPARE_COUNT, code)
                                 for kind in ("boundary", "plain")]})


def paired_p(only_first: int, only_second: int) -> float:
    """Exact two-sided McNemar test on the mutants that only one of two sets caught."""
    n = only_first + only_second
    if n == 0:
        return 1.0
    tail = sum(comb(n, k) for k in range(min(only_first, only_second) + 1)) / 2 ** n
    return round(min(1.0, 2 * tail), 4)


def run_mutation() -> None:
    sets = {"recording": recorder.load()}
    for kind in ("plain", "boundary"):
        for size in MUTATION_SIZES:
            for seed in SEEDS:
                sets[f"{kind}-{size}-{seed}"] = generated.record_orders(kind, seed, size)
    control = mutation.control()
    failed = [name for name, records in sets.items() if mutation.catches(records, control)]
    if failed:
        raise SystemExit(f"control run failed: unchanged code differs on {failed}. No mutant was tested.")
    caught: dict[str, set[str]] = {name: set() for name in sets}
    everything = list(mutation.mutants())
    for number, mutant in enumerate(everything):
        code = mutation.build(mutant)
        for name, records in sets.items():
            if code is None or mutation.catches(records, code):
                caught[name].add(f"{number}")
    rows = [{"set": "recording", "orders": 600, "caught": [len(caught["recording"])]}]
    for kind in ("plain", "boundary"):
        for size in MUTATION_SIZES:
            rows.append({"set": kind, "orders": size,
                         "caught": [len(caught[f"{kind}-{size}-{seed}"]) for seed in SEEDS]})
    recording, plain = caught["recording"], caught["plain-5000-1"]
    survivors = [m.name for n, m in enumerate(everything) if not any(str(n) in c for c in caught.values())]
    only_generated = [m.name for n, m in enumerate(everything)
                      if str(n) not in recording and m.name not in survivors]
    write("mutation", {
        "mutants": len(everything), "control": "clean on every set", "seeds": list(SEEDS), "sets": rows,
        "caught_by_generated_but_not_by_the_recording": only_generated,
        "recording_vs_plain_5000_seed_1": {"only_recording": len(recording - plain),
                                           "only_plain": len(plain - recording),
                                           "paired_p": paired_p(len(recording - plain), len(plain - recording))},
        "survivors": [{"mutant": name, "why": next((why for key, why in SURVIVOR_NOTES.items() if key in name),
                                                    "UNEXPLAINED")} for name in survivors]})


def run_timing() -> None:
    os.environ["LMA_STATE_DIR"] = tempfile.mkdtemp(prefix="lma-bench-")
    records = [r for r in recorder.load() if r["output"]["pricing"]]
    orders = [r["input"] for r in records]

    def slow_pricing(order: dict) -> dict:
        time.sleep(0.005)
        return MODERN["pricing"](order)

    def inline_shadow(order: dict) -> dict:
        """The first version of shadow mode: compare before answering."""
        result = LEGACY["pricing"](order)
        diff_fields(result, slow_pricing(order))
        return result

    def through(mode: str, modern) -> object:
        switches.set_switch("pricing", mode)
        router = Router(modern={"pricing": modern})
        return lambda order: router.handle("pricing", order)

    cases = [("legacy", lambda: through("legacy", MODERN["pricing"])),
             ("shadow", lambda: through("shadow", MODERN["pricing"])),
             ("modern", lambda: through("modern", MODERN["pricing"])),
             ("shadow, new code 5 ms slower", lambda: through("shadow", slow_pricing)),
             ("inline shadow (first version), new code 5 ms slower", lambda: inline_shadow)]
    rows = []
    for name, prepare in cases:
        call = prepare()
        runs = []
        for _ in range(5):
            times = []
            for order in orders:
                started = time.perf_counter()
                call(order)
                times.append((time.perf_counter() - started) * 1e6)
            times.sort()
            runs.append({"p50": median(times), "p99": times[int(len(times) * 0.99)]})
        rows.append({"case": name, "requests_per_run": len(orders), "runs": 5,
                     **{f"{p}_us": {"median": round(median(r[p] for r in runs), 1),
                                    "min": round(min(r[p] for r in runs), 1),
                                    "max": round(max(r[p] for r in runs), 1)} for p in ("p50", "p99")}})
    drills = []
    for _ in range(20):
        switches.set_switch("pricing", "modern")
        drills.append(drill.rollback_during_traffic(Router(), "pricing", records))
    totals = {key: sum(d[key] for d in drills) for key in drills[0] if key not in ("module", "threads", "rollback_ms")}
    write("timing", {"environment": environment(), "router": rows,
                     "rollback_drills": {"drills": len(drills), "threads": 4, **totals,
                                         "rollback_ms": {"median": median(d["rollback_ms"] for d in drills),
                                                         "max": max(d["rollback_ms"] for d in drills)}}})


def environment() -> dict:
    def read(*command: str) -> str:
        done = subprocess.run(command, capture_output=True, text=True, check=False)
        return done.stdout.strip()
    chip = read("sysctl", "-n", "machdep.cpu.brand_string") if sys.platform == "darwin" else platform.processor()
    return {"date": datetime.now(UTC).isoformat(timespec="seconds"),
            "commit": read("git", "rev-parse", "--short", "HEAD"),
            "uncommitted_code": bool(read("git", "status", "--porcelain", "--", "lma", "legacy", "data")),
            "chip": chip, "cores": os.cpu_count(), "system": platform.platform(),
            "python": platform.python_version(), "load_average": [round(x, 2) for x in os.getloadavg()]}


STEPS = {"replay": run_replay, "generated": run_generated, "mutation": run_mutation, "timing": run_timing}

if __name__ == "__main__":
    chosen = sys.argv[1:] or list(STEPS)
    if set(chosen) - set(STEPS):
        raise SystemExit(__doc__)
    for step in chosen:
        STEPS[step]()
