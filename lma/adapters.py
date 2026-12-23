"""One calling convention for every module: order dict in, result dict out."""
from __future__ import annotations

import copy
import threading
from collections.abc import Callable

from legacy import ordmgr
from lma.modern import service

Impl = Callable[[dict], dict]

# The legacy app keeps the current order in module globals, so two threads inside it would mix
# two orders. Everything that calls into it must hold this lock.
LEGACY_LOCK = threading.RLock()


def legacy_pricing(order: dict) -> dict:
    with LEGACY_LOCK:
        return copy.deepcopy(ordmgr.calc_order_price(copy.deepcopy(order)))


def legacy_shipping(order: dict) -> dict:
    # Hidden coupling: ship_cost reads the global g_gross set by calc_order_price.
    with LEGACY_LOCK:
        ordmgr.calc_order_price(copy.deepcopy(order))
        return ordmgr.ship_cost(order)


def legacy_tax(order: dict) -> dict:
    with LEGACY_LOCK:
        price = ordmgr.calc_order_price(copy.deepcopy(order))
        ship = ordmgr.ship_cost(order)
        return {"tax": ordmgr.calc_tax(order, price["subtotal"], ship["cost"])}


LEGACY: dict[str, Impl] = {"pricing": legacy_pricing, "shipping": legacy_shipping, "tax": legacy_tax}
MODERN: dict[str, Impl] = {"pricing": service.price, "shipping": service.ship}
