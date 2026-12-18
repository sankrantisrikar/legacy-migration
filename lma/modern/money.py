"""Cent rounding that reproduces the legacy arithmetic exactly (spec rule PRC-7).

The legacy app keeps money in binary floats and rounds with int(x * 100 + 0.5).
A first rewrite with decimal.Decimal failed the golden master on half-cent
cases (see docs/postmortem.md), so these helpers keep the legacy float steps.
"""
from __future__ import annotations


def round_cents(x: float) -> float:
    return int(x * 100 + 0.5) / 100.0


def truncate_cents(x: float) -> float:
    return int(x * 100) / 100.0
