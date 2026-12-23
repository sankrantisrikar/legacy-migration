"""Order dict in, plain result out: the calling convention the router and the replay use."""
from __future__ import annotations

from .models import Order
from .pricing import price_order
from .shipping import quote_shipping
from .validation import rejection_reasons


def validate(order: dict) -> list[str]:
    return rejection_reasons(Order(**order))


def price(order: dict) -> dict:
    return price_order(Order(**order)).model_dump()


def ship(order: dict) -> dict:
    parsed = Order(**order)
    priced = price_order(parsed)
    # SHP-3: free shipping is decided on gross, before discounts.
    return quote_shipping(parsed, priced.gross).model_dump()
