"""Says which rule a mismatch breaks, without being told what was changed.

For each rule there is one known misreading (`lma.whatif`). If the misread code gives exactly the
answer the new code gave, that rule explains the mismatch. One order can fit several rules, so the
group is decided by the rule that fits the most orders. A mistake outside the catalogue gets no name.
"""
from __future__ import annotations

import re
from collections import Counter

from lma.approvals import SPEC_DIR
from lma.harness import run_safely
from lma.whatif import WRONG_RULES, build_wrong

UNKNOWN = "no known rule"


def fitting_rules(mismatch: dict) -> list[str]:
    """Rules whose misreading reproduces the new output for this order."""
    fits = []
    for name, wrong in WRONG_RULES.items():
        code, module = build_wrong(name), mismatch["module"]
        if module == "validation":
            reasons = run_safely(code.validate, mismatch["input"])
            output = reasons if isinstance(reasons, dict) else {"accepted": not reasons}
        else:
            output = run_safely(code.impls[module], mismatch["input"])
        if output == mismatch["modern"]:
            fits.append(wrong.rule)
    return fits


def group_by_rule(mismatches: list[dict]) -> list[dict]:
    """Groups, largest first: {"rule", "orders": [(mismatch, other rules that also fit)]}."""
    fits = [fitting_rules(m) for m in mismatches]
    votes = Counter(rule for rules in fits for rule in rules)
    groups: dict[str, list] = {}
    for mismatch, rules in zip(mismatches, fits, strict=True):
        best = max(rules, key=lambda rule: votes[rule]) if rules else UNKNOWN
        groups.setdefault(best, []).append((mismatch, [r for r in rules if r != best]))
    return [{"rule": rule, "orders": orders}
            for rule, orders in sorted(groups.items(), key=lambda item: -len(item[1]))]


def rule_texts() -> dict[str, str]:
    """Rule id to its wording in the reviewed specs."""
    texts = {}
    for path in sorted(SPEC_DIR.glob("*.md")):
        for rule, text in re.findall(r"^- \*\*([A-Z]{3}-\d+)\*\* (.+)$", path.read_text(), re.MULTILINE):
            texts[rule] = text
    return texts


def rows(module: str, order: dict, old: dict, new: dict) -> list[dict]:
    """Both outputs line by line in calculation order, so the first difference is nearest the cause."""
    if "error" in new:
        return [_row("Result", "an answer", f"error: {new['error']}")]
    if module == "validation":
        words = {True: "accepted", False: "rejected"}
        return [_row("Decision", words[old["accepted"]], words[new["accepted"]])]
    if module == "shipping":
        return [_row("Method used", old["method"], new["method"]),
                _row("Billable kg", old["kg"], new["kg"]),
                _row("Shipping cost", _money(old["cost"]), _money(new["cost"]))]
    out = []
    for number, (line, a, b) in enumerate(zip(order["lines"], old["lines"], new["lines"], strict=True), 1):
        label = f"Line {number}: {line['qty']} × {line['sku']} at {line['price']}"
        out.append(_row(f"{label}, discount type", _kind(a["kind"]), _kind(b["kind"])))
        out.append(_row(f"{label}, net", _money(a["net"]), _money(b["net"])))
    for key, label in (("gross", "Gross"), ("discount", "Discount"), ("loyalty", "Loyalty discount"),
                       ("small_order_fee", "Small order fee"), ("subtotal", "Subtotal")):
        out.append(_row(label, _money(old[key]), _money(new[key])))
    return out


def _row(label: str, old, new) -> dict:
    return {"label": label, "old": str(old), "new": str(new), "same": old == new}


def _money(value: float) -> str:
    text = f"{value:.2f}"
    return text if float(text) == value else repr(value)


def _kind(kind: str) -> str:
    return {"NONE": "none", "VOL": "volume", "PROMO": "promo"}.get(kind, kind)
