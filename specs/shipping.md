# Reviewed spec: shipping

Legacy source: `legacy/ordmgr.py`, function `ship_cost`.
Written by a reviewer from `specs/shipping.draft.md` and from reading the code.
Modern code: `lma/modern/shipping.py`. Each rule id below is cited there.
Status lives in the approval store, not in this file. Check it with `python -m lma status`.

Inputs: region, ship method, lines of (qty, weight), and the order gross from pricing.
Outputs: method actually used, cost, billable kg.

## Rules

- **SHP-1** Methods: PKP (pickup) costs 0 and reports 0 kg. EXP is express. QUIRK: any other value, including unknown codes, is treated as STD without an error. Legacy `ship_cost` lines 150 to 153. Decision: preserve.
- **SHP-2** QUIRK: express is not offered in region "NR". An express order there is silently downgraded to standard and priced as standard. Legacy `ship_cost` lines 154 to 155. Decision: preserve.
- **SHP-3** Free standard shipping when the order amount is 150.00 or more. QUIRK: the amount is the GROSS before discounts, read from the global `g_gross` that pricing sets. An order can ship free while its discounted subtotal is under 150. Express is never free. Region "IS" is never free. Legacy `ship_cost` line 157. Decision: preserve. The modern function takes gross as an explicit argument.
- **SHP-4** Standard cost is 4.50 plus 1.25 per billable kg. QUIRK: billable kg is `int(weight) + 1`, so exactly 2.0 kg bills as 3 kg and 0 kg bills as 1 kg. Legacy `ship_cost` lines 156 and 162. Decision: preserve.
- **SHP-5** Express cost is the standard cost times 1.8, rounded to cents. QUIRK: above 30 kg (strictly more than 30) the cost is a flat 55.00 for both methods, so the express multiplier is lost. Legacy `ship_cost` lines 159 to 164. Decision: preserve.
- **SHP-6** Region "IS" adds 12.00 on top of whatever was computed, including the heavy flat rate. Legacy `ship_cost` lines 165 to 166. Decision: preserve.
- **SHP-7** QUIRK: weight is a running binary float sum of qty times weight in line order. 100 units of 0.57 kg sum to 56.99999999999999 and bill as 57 kg, not 58. The modern code must sum the same way. Legacy `ship_cost` lines 145 to 147. Decision: preserve for now. Found by the golden master after boundary orders were added, see `docs/postmortem.md`.

## Not carried over

- `ShipCostZone` is never called. Not migrated.

## Reviewer sign-off checklist

- [x] The strict comparison `w > 30` is covered (SHP-5).
- [x] The hidden input `g_gross` is covered and made explicit (SHP-3).
- [x] Every special value is covered ("PKP", "EXP", "STD" in SHP-1, "NR" in SHP-2, "IS" in SHP-3 and SHP-6).
- [x] Every rounding step is covered (SHP-4, SHP-5, SHP-7).
- [ ] Warehouse owner has confirmed the decisions. Not done: this is a synthetic scenario with no warehouse owner.
