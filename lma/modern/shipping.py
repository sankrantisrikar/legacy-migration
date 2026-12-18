"""Modern shipping module. Pure functions, no global state.

Every rule cites the approved spec in specs/shipping.md (rule ids SHP-n).
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import Order, ShipResult
from .money import round_cents


@dataclass(frozen=True)
class ShippingRules:
    free_shipping_from: float = 150.0        # SHP-3, compared with GROSS
    base: float = 4.5
    per_kg: float = 1.25
    express_multiplier: float = 1.8
    heavy_above_kg: float = 30               # SHP-5
    heavy_flat: float = 55.0
    island_region: str = "IS"                # SHP-6
    island_surcharge: float = 12.0
    no_express_regions: tuple[str, ...] = ("NR",)   # SHP-2
    extra_billable_kg: int = 1               # SHP-4


DEFAULT_RULES = ShippingRules()


def quote_shipping(order: Order, gross: float, rules: ShippingRules = DEFAULT_RULES) -> ShipResult:
    """`gross` is the order total BEFORE discounts (SHP-3).

    The legacy code read it from a global set by pricing. Here it is an argument.
    """
    # SHP-7: weight is a running binary float sum in line order, as in legacy.
    weight = 0.0
    for line in order.lines:
        weight += line.qty * line.weight
    if order.ship == "PKP":
        return ShipResult(method="PKP", cost=0.0, kg=0)
    # SHP-1: any unknown method is treated as standard.
    method = "EXP" if order.ship == "EXP" else "STD"
    if method == "EXP" and order.region in rules.no_express_regions:
        method = "STD"   # SHP-2: silent downgrade, no error
    # SHP-4: billable kg is whole kg plus one, so exactly 2.0 kg bills as 3.
    kg = int(weight) + rules.extra_billable_kg
    island = order.region == rules.island_region
    # SHP-3: free standard shipping is decided on gross, and never for the island.
    if gross >= rules.free_shipping_from and not island and method == "STD":
        return ShipResult(method=method, cost=0.0, kg=kg)
    if weight > rules.heavy_above_kg:
        cost = rules.heavy_flat          # SHP-5: flat rate, the express multiplier is lost
    else:
        cost = rules.base + rules.per_kg * kg
        if method == "EXP":
            cost = round_cents(cost * rules.express_multiplier)
    if island:
        cost += rules.island_surcharge   # SHP-6: added on top, also on the heavy flat rate
    return ShipResult(method=method, cost=round_cents(cost), kg=kg)
