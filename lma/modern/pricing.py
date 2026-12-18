"""Modern pricing module. Pure functions, no global state.

Every rule cites the approved spec in specs/pricing.md (rule ids PRC-n).
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import Order, PricedLine, PriceResult
from .money import round_cents, truncate_cents


@dataclass(frozen=True)
class PricingRules:
    # (quantity threshold, inclusive?, rate). Later tiers override earlier ones.
    # PRC-1: the first two tiers are exclusive, so qty 10 and qty 50 get the lower tier.
    volume_tiers: tuple[tuple[int, bool, float], ...] = (
        (10, False, 0.05), (50, False, 0.10), (100, True, 0.15))
    promo_rates: tuple[tuple[str, float], ...] = (
        ("SAVE10", 0.10), ("WELCOME5", 0.05), ("BULK7", 0.075))
    promo_stacks_with_volume: bool = False   # PRC-2
    loyalty_rates: tuple[tuple[str, float], ...] = (("GOLD", 0.03), ("SILVER", 0.01))  # PRC-5
    small_order_below: float = 25.0          # PRC-6
    small_order_fee: float = 3.5
    fee_exempt_regions: tuple[str, ...] = ("IS",)


DEFAULT_RULES = PricingRules()


def line_discount_rate(qty: int, promo: str, rules: PricingRules) -> tuple[float, str]:
    rate, kind = 0.0, "NONE"
    for threshold, inclusive, tier_rate in rules.volume_tiers:
        if qty > threshold or (inclusive and qty == threshold):
            rate, kind = tier_rate, "VOL"
    promos = dict(rules.promo_rates)
    if promo in promos:
        # PRC-2: a valid promo code replaces the volume discount, even a larger one.
        rate = rate + promos[promo] if rules.promo_stacks_with_volume else promos[promo]
        kind = "PROMO"
    return rate, kind


def price_order(order: Order, rules: PricingRules = DEFAULT_RULES) -> PriceResult:
    # PRC-3: codes are trimmed but matched case-sensitively ("save10" is ignored).
    promo = (order.promo or "").strip()
    gross_total = 0.0
    discount_total = 0.0
    subtotal = 0.0
    lines: list[PricedLine] = []
    for line in order.lines:
        gross = line.qty * line.price
        rate, kind = line_discount_rate(line.qty, promo, rules)
        # PRC-4: the discount is rounded per line, before the lines are summed.
        discount = round_cents(gross * rate)
        net = round_cents(gross - discount)
        gross_total += gross
        discount_total += discount
        subtotal += net
        lines.append(PricedLine(sku=line.sku, net=net, kind=kind))
    subtotal = round_cents(subtotal)
    # PRC-5: loyalty comes off the summed subtotal and is truncated, not rounded.
    # The tier is matched case-sensitively ("gold" gets nothing).
    loyalty = truncate_cents(subtotal * dict(rules.loyalty_rates).get(order.cust_type, 0.0))
    subtotal = round_cents(subtotal - loyalty)
    # PRC-6: small order fee on the discounted subtotal, never in the island region.
    fee = 0.0
    if subtotal < rules.small_order_below and order.region not in rules.fee_exempt_regions:
        fee = rules.small_order_fee
    subtotal = round_cents(subtotal + fee)
    return PriceResult(gross=round_cents(gross_total), discount=round_cents(discount_total),
                       loyalty=loyalty, small_order_fee=fee, subtotal=subtotal, lines=lines)
