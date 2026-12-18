"""Seeded generator of synthetic orders. Same seed, same orders."""
from __future__ import annotations

import random

SKUS = ["A100", "A200", "B300", "B310", "C400", "C410", "D500", "E600"] * 3 + ["Z999"]
PRICES = [0.99, 1.15, 2.49, 2.49, 4.25, 4.25, 7.35, 12.5, 19.99, 24.95, 49.9, 129.5, 0.125, 3.335]
WEIGHTS = [0.0, 0.05, 0.1, 0.25, 0.57, 0.7, 1.0, 1.1, 2.0, 2.5, 6.0]
EDGE_QTYS = [1, 2, 9, 10, 11, 49, 50, 51, 99, 100, 101]
REGIONS = ["NR", "SR", "EA", "WE", "IS", "ZZ"]
PROMOS = ["", "", "", "SAVE10", "WELCOME5", "BULK7", "save10", " SAVE10 ", "EXPIRED1", None]
CUST = ["STD", "STD", "GOLD", "SILVER", "STAFF", "gold"]
SHIP = ["STD", "STD", "EXP", "PKP", "AIR"]
EVENTS = [[], [], ["PAY"], ["PAY", "SHIP"], ["CANCEL"], ["PAY", "CANCEL"],
          ["SHIP"], ["PAY", "SHIP", "RETURN"], ["CANCEL", "PAY"]]


def _line(rng: random.Random, qty: int | None = None) -> dict:
    if qty is None:
        qty = rng.choice(EDGE_QTYS) if rng.random() < 0.3 else rng.randint(1, 20)
    return {"sku": rng.choice(SKUS), "qty": qty,
            "price": rng.choice(PRICES), "weight": rng.choice(WEIGHTS)}


def generate_orders(seed: int = 42, count: int = 600) -> list[dict]:
    """Return `count` orders. The first block is a fixed edge-case grid."""
    rng = random.Random(seed)
    orders: list[dict] = []

    def add(region, cust, promo, ship, lines, events):
        orders.append({"id": f"ORD-{len(orders) + 1:05d}", "region": region,
                       "cust_type": cust, "promo": promo, "ship": ship,
                       "lines": lines, "events": events})

    # Edge grid: every threshold quantity, with and without a promo code.
    for qty in EDGE_QTYS:
        for promo in ("", "WELCOME5"):
            add("SR", "STD", promo, "STD", [_line(rng, qty)], [])
    # Every region with every shipping method.
    for region in REGIONS:
        for ship in ("STD", "EXP", "PKP"):
            add(region, "GOLD", "", ship, [_line(rng), _line(rng)], ["PAY"])
    # Invalid orders: no lines, zero and negative quantity.
    add("NR", "STD", "", "STD", [], [])
    add("NR", "STD", "", "STD", [_line(rng, 0)], [])
    add("EA", "GOLD", "SAVE10", "EXP", [_line(rng, 5), _line(rng, -1)], ["PAY"])

    # Boundary cases found while reading the legacy code.
    def ln(qty, price, weight, sku="A100"):
        return {"sku": sku, "qty": qty, "price": price, "weight": weight}

    for ship in ("STD", "EXP"):
        for region in ("SR", "IS"):
            add(region, "STD", "", ship, [ln(12, 12.5, 0.1)], [])            # gross exactly 150.00
            add(region, "STD", "SAVE10", ship, [ln(13, 12.5, 0.1)], [])      # gross over 150, net under
            add(region, "STD", "", ship, [ln(1, 4.25, 2.0)], [])             # exactly 2.0 kg
            add(region, "STD", "", ship, [ln(5, 2.49, 6.0)], [])             # exactly 30 kg
            add(region, "STD", "", ship, [ln(6, 2.49, 6.0)], [])             # over 30 kg
            add(region, "STD", "", ship, [ln(3, 2.49, 0.05), ln(5, 2.49, 0.57)], [])   # float sum just under 3 kg
            add(region, "STD", "", ship, [ln(1, 2.49, 0.1), ln(7, 2.49, 0.7)], [])     # float sum just under 5 kg
            add(region, "STD", "", ship, [ln(100, 0.125, 0.57)], [])         # float product just under 57 kg
    add("SR", "STD", "", "PKP", [ln(2, 12.5, 0.25)], [])                     # subtotal exactly 25.00
    add("SR", "GOLD", "", "PKP", [ln(2, 12.5, 0.25)], [])                    # loyalty pushes it under 25

    while len(orders) < count:
        lines = [_line(rng) for _ in range(rng.choice([1, 1, 2, 2, 3, 5]))]
        add(rng.choice(REGIONS), rng.choice(CUST), rng.choice(PROMOS),
            rng.choice(SHIP), lines, list(rng.choice(EVENTS)))
    return orders[:count]
