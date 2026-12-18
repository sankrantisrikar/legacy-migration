# Reviewed spec: pricing

Legacy source: `legacy/ordmgr.py`, functions `PriceLine`, `calc_order_price`, `rnd2`, `trunc2`.
Written by a reviewer from `specs/pricing.draft.md` and from reading the code.
Modern code: `lma/modern/pricing.py`. Each rule id below is cited there.
Status lives in the approval store, not in this file. Check it with `python -m lma status`.

Inputs: region, cust_type, promo, and lines of (sku, qty, price).
Outputs: gross, discount, loyalty, small_order_fee, subtotal, and per line net and discount kind.

## Rules

- **PRC-1** Volume discount per line by quantity: more than 10 gives 5%, more than 50 gives 10%, 100 or more gives 15%. QUIRK: the first two tiers are exclusive and the third is inclusive, so qty 10 gets 0% and qty 50 gets 5%. Legacy `PriceLine` lines 79 to 85. Decision: preserve.
- **PRC-2** Promo codes SAVE10 (10%), WELCOME5 (5%), BULK7 (7.5%). QUIRK: a valid promo code replaces the volume discount on every line. They never stack. A customer with 100 units and WELCOME5 gets 5%, not 15%. Legacy `PriceLine` lines 86 to 88. Decision: preserve.
- **PRC-3** The promo code is trimmed of spaces, then matched with exact case. QUIRK: "save10" and unknown codes are ignored without an error. Legacy `calc_order_price` lines 106 to 109 and `PriceLine` line 86. Decision: preserve.
- **PRC-4** QUIRK: the discount is rounded to cents on each line, and each line net is rounded again, before the lines are summed. Order totals can differ by a cent from rounding once at the end. Legacy `PriceLine` line 89 and `calc_order_price` line 112. Decision: preserve.
- **PRC-5** Loyalty discount on the summed subtotal: GOLD 3%, SILVER 1%. QUIRK: this amount is truncated to cents, not rounded. The tier name is case-sensitive, so "gold" gets nothing. STAFF gets nothing (the branch is dead code). Legacy `calc_order_price` lines 120 to 128. Decision: preserve.
- **PRC-6** Small order fee of 3.50 when the subtotal after discounts is below 25.00. Exactly 25.00 pays no fee. QUIRK: the island region "IS" never pays the fee. Legacy `calc_order_price` lines 131 to 134. Decision: preserve.
- **PRC-7** QUIRK: money is held in binary floats and rounded with `int(x * 100 + 0.5) / 100`. Half-cent cases such as 1.035 can round down because the float is stored as 1.03499. The modern code must use the same float steps in the same order. Legacy `rnd2` line 66 and `trunc2` line 70. Decision: preserve for now. Found by the golden master, see `docs/postmortem.md`.
- **PRC-8** Gross is the sum of qty times price over all lines, rounded once at the end. It is also written to the global `g_gross`, which shipping reads (see SHP-3). Legacy `calc_order_price` line 135.

## Not carried over

- `calc_discount_OLD` is never called. Not migrated.
- The STAFF 50% branch is under `if 0`. Not migrated.

## Reviewer sign-off checklist

- [x] Every strict comparison in the draft checklist is covered by a rule (PRC-1, PRC-6).
- [x] Every rounding step in the draft is covered (PRC-4, PRC-5, PRC-7).
- [x] Every special value is covered ("IS" in PRC-6, "GOLD", "SILVER", "STAFF" in PRC-5).
- [x] Each quirk has a preserve or fix decision. Rationale is in `docs/decisions.md`.
- [ ] Business owner has confirmed the decisions. Not done: this is a synthetic scenario with no business owner.
