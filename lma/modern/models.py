"""Typed request and response models shared by the modern modules."""
from __future__ import annotations

from pydantic import BaseModel


class Line(BaseModel):
    sku: str
    qty: int
    price: float
    weight: float = 0.0


class Order(BaseModel):
    id: str
    region: str
    cust_type: str = "STD"
    promo: str | None = None
    ship: str = "STD"
    lines: list[Line]
    events: list[str] = []


class PricedLine(BaseModel):
    sku: str
    net: float
    kind: str


class PriceResult(BaseModel):
    gross: float
    discount: float
    loyalty: float
    small_order_fee: float
    subtotal: float
    lines: list[PricedLine]


class ShipResult(BaseModel):
    method: str
    cost: float
    kg: int
