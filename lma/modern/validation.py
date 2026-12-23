"""Modern order validation. Every rule cites specs/validation.md (rule ids VAL-n)."""
from __future__ import annotations

from .models import Order


def rejection_reasons(order: Order) -> list[str]:
    """Return why the order is refused. An empty list means it is accepted."""
    reasons = []
    if len(order.lines) == 0:
        reasons.append("VAL-1: the order has no lines")
    for number, line in enumerate(order.lines, start=1):
        if line.qty <= 0:
            reasons.append(f"VAL-2: line {number} has quantity {line.qty}")
    return reasons
