"""Compares old and new code on generated orders, beyond the recording.

Two generators cover the same fields. `boundary_order` aims at the edges: quantity tiers, whole
kilograms, 30 kg, half cents, a gross of 150.00 and a subtotal of 25.00. `plain_order` draws ordinary
values at random and is the comparison: it shows what aiming at the edges adds.
"""
from __future__ import annotations

import random
from collections import Counter

from lma import harness, recorder
from lma.variants import ModernCode

SKUS = ["A100", "A200", "B300", "C400", "D500", "Z999"]
REGIONS = ["NR", "SR", "EA", "WE", "IS", "ZZ"]
QTY_EDGES = [1, 2, 9, 10, 11, 49, 50, 51, 99, 100, 101, 1000]
HALF_CENT_PRICES = [0.005, 0.125, 0.145, 1.005, 1.15, 2.675, 3.335, 10.075]
ODD_REGIONS = [*REGIONS, "is", "IS ", "", None]
ODD_PROMOS = [None, "", "SAVE10", "WELCOME5", "BULK7", " SAVE10 ", "\tBULK7\n", "save10", "SAVE 10", "SPRING"]
ODD_CUSTOMERS = ["STD", "GOLD", "SILVER", "STAFF", "gold", "GOLD ", "", None]
ODD_METHODS = ["STD", "EXP", "PKP", "AIR", "exp", "PKP ", "", None]


def plain_order(rng: random.Random, number: int) -> dict:
    lines = [{"sku": rng.choice(SKUS), "qty": rng.randint(1, 150), "price": round(rng.uniform(0.5, 150), 2),
              "weight": round(rng.uniform(0, 5), 2)} for _ in range(rng.randint(1, 5))]
    return {"id": f"PLAIN-{number}", "region": rng.choice(REGIONS),
            "cust_type": rng.choice(["STD", "GOLD", "SILVER", "STAFF"]),
            "promo": rng.choice(["", "", "SAVE10", "WELCOME5", "BULK7"]),
            "ship": rng.choice(["STD", "STD", "EXP", "PKP"]), "lines": lines, "events": []}


def boundary_order(rng: random.Random, number: int) -> dict:
    lines = [_boundary_line(rng) for _ in range(rng.choice([1, 1, 1, 2, 2, 3, 6]))]
    roll = rng.random()
    if roll < 0.01:
        lines = []
    elif roll < 0.03:
        rng.choice(lines)["qty"] = rng.choice([0, -1])
    order = {"id": f"EDGE-{number}", "region": rng.choice(ODD_REGIONS), "cust_type": rng.choice(ODD_CUSTOMERS),
             "promo": rng.choice(ODD_PROMOS), "ship": rng.choice(ODD_METHODS), "lines": lines, "events": []}
    for optional in ("cust_type", "promo", "ship"):
        if rng.random() < 0.05:
            del order[optional]
    return order


def _boundary_line(rng: random.Random) -> dict:
    qty = rng.choice(QTY_EDGES) if rng.random() < 0.6 else rng.randint(1, 150)
    nudge = rng.choice([0, 0, 0, -0.01, 0.01])
    price = rng.choice([
        max(0.0, round(rng.choice([25.0, 150.0]) / qty + nudge, 4)),   # line total on or beside a limit
        rng.choice(HALF_CENT_PRICES),
        round(rng.uniform(0, 200), 3),                                 # three decimals gives half cents
        0.0])
    weight = rng.choice([
        max(0.0, round(rng.choice([1, 2, 3, 30, 57]) / qty + nudge, 4)),   # whole kilograms or beside them
        rng.choice([0.0, 0.05, 0.1, 0.57, 0.7, 1.1]),
        round(rng.uniform(0, 5), 2)])
    return {"sku": rng.choice(SKUS), "qty": qty, "price": price, "weight": weight}


GENERATORS = {"plain": plain_order, "boundary": boundary_order}


def record_orders(kind: str, seed: int, count: int) -> list[dict]:
    """Generate orders and record the answer of the legacy entry point for each one."""
    rng = random.Random(f"{kind}-{seed}")
    return recorder.run_legacy([GENERATORS[kind](rng, number) for number in range(count)])


def edges_hit(records: list[dict]) -> dict[str, int]:
    """How many orders landed exactly on each limit, so 'boundary' is a measured claim."""
    hits: Counter = Counter()
    for record in records:
        order, priced = record["input"], record["output"]["pricing"]
        if priced is None:
            hits["rejected by validation"] += 1
            continue
        weight = sum(line["qty"] * line["weight"] for line in order["lines"])
        hits["quantity exactly 10, 50 or 100"] += any(line["qty"] in (10, 50, 100) for line in order["lines"])
        hits["gross exactly 150.00"] += priced["gross"] == 150.0
        hits["subtotal before the fee exactly 25.00"] += (
            priced["small_order_fee"] == 0 and priced["subtotal"] == 25.0)
        hits["weight exactly 30 kg"] += abs(weight - 30) < 1e-9
        hits["weight within float error of a whole kilogram"] += (
            weight > 0 and abs(weight - round(weight)) < 1e-9)
    return dict(sorted(hits.items()))


def compare(kind: str, seed: int, count: int, code: ModernCode) -> dict:
    records = record_orders(kind, seed, count)
    report = harness.replay(records, code.impls, code.validate)
    return {"kind": kind, "seed": seed, "generated": count,
            "rejected_by_both": len(report.rejections), "compared": report.compared,
            "mismatches": {module: report.compared[module] - report.matches[module] for module in report.compared},
            "first_mismatches": report.mismatches[:3], "edges_hit": edges_hit(records)}
