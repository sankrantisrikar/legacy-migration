"""Deliberately wrong rules: one plausible misreading of each rule in the specs.

Most of them "fix" a quirk the way a tidy-minded developer would. They have two uses: they show
that the replay catches them, and `lma.explain` uses them to say which rule a mismatch breaks.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from lma.variants import ModernCode, build, source


@dataclass(frozen=True)
class WrongRule:
    rule: str
    module: str
    title: str
    file: str
    edits: tuple[tuple[str, str], ...]   # (text in the real source, replacement)


WRONG_RULES: dict[str, WrongRule] = {
    "inclusive_tiers": WrongRule("PRC-1", "pricing", "Make the 10 and 50 unit tiers inclusive", "pricing", (
        ("(10, False, 0.05), (50, False, 0.10)", "(10, True, 0.05), (50, True, 0.10)"),)),
    "stack_promo": WrongRule("PRC-2", "pricing", "Add the promo on top of the volume discount", "pricing", (
        ("promo_stacks_with_volume: bool = False", "promo_stacks_with_volume: bool = True"),)),
    "ignore_promo_case": WrongRule("PRC-3", "pricing", "Accept promo codes in any letter case", "pricing", (
        ('(order.promo or "").strip()', '(order.promo or "").strip().upper()'),)),
    "round_once": WrongRule("PRC-4", "pricing", "Round once at the end, not on each line", "pricing", (
        ("discount = round_cents(gross * rate)", "discount = gross * rate"),
        ("net = round_cents(gross - discount)", "net = gross - discount"))),
    "round_loyalty": WrongRule("PRC-5", "pricing", "Round the loyalty discount to the nearest cent", "pricing", (
        ("loyalty = truncate_cents(", "loyalty = round_cents("),)),
    "island_fee": WrongRule("PRC-6", "pricing", "Charge the small order fee in every region", "pricing", (
        ('fee_exempt_regions: tuple[str, ...] = ("IS",)', "fee_exempt_regions: tuple[str, ...] = ()"),)),
    "exact_half_cents": WrongRule("PRC-7", "pricing", "Round half cents up exactly", "money", (
        ("int(x * 100 + 0.5) / 100.0", "int(round(x * 100, 6) + 0.5) / 100.0"),)),
    "round_gross_per_line": WrongRule("PRC-8", "pricing", "Round gross on each line", "pricing", (
        ("gross_total += gross", "gross_total += round_cents(gross)"),)),
    "unknown_is_express": WrongRule("SHP-1", "shipping", "Treat unknown methods as express", "shipping", (
        ('"EXP" if order.ship == "EXP" else "STD"', '"STD" if order.ship == "STD" else "EXP"'),)),
    "express_everywhere": WrongRule("SHP-2", "shipping", "Offer express in the north", "shipping", (
        ('no_express_regions: tuple[str, ...] = ("NR",)', "no_express_regions: tuple[str, ...] = ()"),)),
    "free_ship_on_subtotal": WrongRule("SHP-3", "shipping", "Decide free shipping after discounts", "service", (
        ("quote_shipping(parsed, priced.gross)", "quote_shipping(parsed, priced.subtotal)"),)),
    "bill_exact_kg": WrongRule("SHP-4", "shipping", "Bill whole kilograms without the extra one", "shipping", (
        ("extra_billable_kg: int = 1", "extra_billable_kg: int = 0"),)),
    "heavy_express": WrongRule("SHP-5", "shipping", "Apply the express multiplier to heavy orders", "shipping", (
        ("cost = rules.heavy_flat",
         'cost = rules.heavy_flat * (rules.express_multiplier if method == "EXP" else 1)'),)),
    "no_heavy_surcharge": WrongRule("SHP-6", "shipping", "Skip the island surcharge on heavy orders", "shipping", (
        ("    if island:", "    if island and weight <= rules.heavy_above_kg:"),)),
    "exact_weight": WrongRule("SHP-7", "shipping", "Clean up the float weight before billing", "shipping", (
        ("kg = int(weight)", "kg = int(round(weight, 6))"),)),
    "accept_empty": WrongRule("VAL-1", "validation", "Accept an order with no lines", "validation", (
        ("if len(order.lines) == 0:", "if False:"),)),
    "accept_zero_qty": WrongRule("VAL-2", "validation", "Reject only negative quantities", "validation", (
        ("line.qty <= 0", "line.qty < 0"),)),
}


def changed_source(name: str) -> str:
    wrong = WRONG_RULES[name]
    text = source(wrong.file)
    for old, new in wrong.edits:
        if text.count(old) != 1:
            raise ValueError(f"{name}: expected {old!r} exactly once in {wrong.file}.py")
        text = text.replace(old, new)
    return text


@cache
def build_wrong(name: str) -> ModernCode:
    return build({WRONG_RULES[name].file: changed_source(name)})


def code_diff(name: str) -> dict:
    """The changed lines, for people to read."""
    wrong = WRONG_RULES[name]
    pairs = zip(source(wrong.file).splitlines(), changed_source(name).splitlines(), strict=True)
    lines = [{"number": number, "old": old.strip(), "new": new.strip()}
             for number, (old, new) in enumerate(pairs, start=1) if old != new]
    return {"file": f"lma/modern/{wrong.file}.py", "lines": lines}
