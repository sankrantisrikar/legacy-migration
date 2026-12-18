"""One calling convention for every module: order dict in, result dict out."""
from __future__ import annotations

import copy
from typing import Callable

from legacy import ordmgr
from lma.modern import pricing, shipping
from lma.modern.models import Order

Impl = Callable[[dict], dict]


def legacy_pricing(order: dict) -> dict:
    return copy.deepcopy(ordmgr.calc_order_price(copy.deepcopy(order)))


def legacy_shipping(order: dict) -> dict:
    # Hidden coupling: ship_cost reads the global g_gross set by calc_order_price.
    ordmgr.calc_order_price(copy.deepcopy(order))
    return ordmgr.ship_cost(order)


def legacy_tax(order: dict) -> dict:
    price = ordmgr.calc_order_price(copy.deepcopy(order))
    ship = ordmgr.ship_cost(order)
    return {"tax": ordmgr.calc_tax(order, price["subtotal"], ship["cost"])}


def modern_pricing(order: dict, rules: pricing.PricingRules = pricing.DEFAULT_RULES) -> dict:
    return pricing.price_order(Order(**order), rules).model_dump()


def modern_shipping(order: dict, rules: shipping.ShippingRules = shipping.DEFAULT_RULES,
                    basis: str = "gross") -> dict:
    parsed = Order(**order)
    priced = pricing.price_order(parsed)
    # SHP-3: the legacy free-shipping test uses gross. "subtotal" exists for what-if runs.
    amount = priced.gross if basis == "gross" else priced.subtotal
    return shipping.quote_shipping(parsed, amount, rules).model_dump()


LEGACY: dict[str, Impl] = {"pricing": legacy_pricing, "shipping": legacy_shipping,
                           "tax": legacy_tax}
MODERN: dict[str, Impl] = {"pricing": modern_pricing, "shipping": modern_shipping}
