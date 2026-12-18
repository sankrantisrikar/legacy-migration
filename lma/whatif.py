"""Deliberately wrong changes. Each one "fixes" a quirk the way a tidy-minded
developer would. They exist to show that the golden master catches them."""
from __future__ import annotations

from dataclasses import replace

from lma import adapters
from lma.modern import pricing, shipping

_P, _S = pricing.DEFAULT_RULES, shipping.DEFAULT_RULES

WRONG_CHANGES: dict[str, tuple[str, adapters.Impl, str]] = {
    "inclusive_tiers": ("pricing", lambda o: adapters.modern_pricing(o, replace(
        _P, volume_tiers=((10, True, 0.05), (50, True, 0.10), (100, True, 0.15)))),
        "PRC-1: make every volume tier inclusive (qty >= 10, >= 50)"),
    "stack_promo": ("pricing", lambda o: adapters.modern_pricing(o, replace(
        _P, promo_stacks_with_volume=True)),
        "PRC-2: add the promo rate on top of the volume discount"),
    "free_ship_on_subtotal": ("shipping", lambda o: adapters.modern_shipping(o, basis="subtotal"),
                              "SHP-3: decide free shipping on the discounted subtotal"),
    "bill_exact_kg": ("shipping", lambda o: adapters.modern_shipping(o, replace(
        _S, extra_billable_kg=0)), "SHP-4: bill whole kg without the extra one"),
}


def impls_with(change: str) -> dict[str, adapters.Impl]:
    module, impl, _ = WRONG_CHANGES[change]
    return {**adapters.MODERN, module: impl}
