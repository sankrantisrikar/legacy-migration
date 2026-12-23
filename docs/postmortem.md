# Postmortem: the first rewrite failed the golden master

This happened during the build of this project. All numbers are from runs in the build environment.

## Summary

The first rewrite of pricing and shipping used `decimal.Decimal` for money and weight. That is the usual modern choice. The harness reported 37 pricing mismatches out of 597 compared transactions. Shipping reported 0 mismatches, which turned out to be a false pass caused by a gap in the recorded inputs.

## Timeline

1. Recorded 600 orders from the legacy app (seed 42).
2. Wrote the modern pricing and shipping with `Decimal` and `ROUND_HALF_UP`.
3. First replay: pricing 560 matches and 37 mismatches. Shipping 597 matches and 0 mismatches.
4. Grouped the pricing mismatches by field. The largest groups were `discount` with one line `net` and `subtotal`. Seven were `gross` only. The cases inspected were off by one cent.
5. Took one small case: 18 units at 1.15 with the 5% volume discount. The exact discount is 1.035. Legacy gave 1.03. The Decimal code gave 1.04.
6. Asked whether shipping had the same problem. Compared a float sum with a Decimal sum of the weights for all 600 recorded orders. They gave the same whole kg in every one. So the recording could not have caught it.
7. Searched for weight combinations where float and Decimal disagree. Found several, for example 100 units of 0.57 kg, which sums to 56.99999999999999 in float.
8. Added 34 fixed boundary orders to the generator (still 600 in total) and recorded again.
9. Second replay of the same Decimal code: pricing 561 matches and 36 mismatches. Shipping 585 matches and 12 mismatches.
10. Rewrote both modules to repeat the legacy float steps in the same order. Third replay: pricing 597 of 597, shipping 597 of 597.

## Root cause

The legacy app keeps money in binary floats and rounds with `int(x * 100 + 0.5) / 100`. A value like 1.035 is stored as slightly less than 1.035, so it rounds down. Decimal arithmetic rounds the exact value up. The same applies to weights: `int()` of a float sum that lands just under a whole number drops a full kg.

So "use exact decimal arithmetic" is a behavior change. It is the right long-term fix, and it is wrong for a migration that promises no change.

The second cause is about the process. The first recording had no order where the float weight sum and the exact sum fell on different sides of a whole kg. The harness can only catch what the inputs exercise.

## How it was found

- The pricing problem: the harness, on the first run. Reading the two versions side by side did not reveal it.
- The shipping problem: a direct question ("does the same root cause apply elsewhere?") and a script, after the pricing result. The harness alone would have passed it.

## What changed

- `lma/modern/money.py` now holds `round_cents` and `truncate_cents`, which repeat the legacy float steps. Pricing and shipping use floats in the legacy order of operations.
- Two rules were added to the specs: PRC-7 (float money) and SHP-7 (float weight sum). Both are marked "preserve for now".
- The generator gained 34 boundary orders: gross exactly 150.00, weight exactly 2.0 kg and 30 kg, float sums just under 3, 5 and 57 kg, subtotal exactly 25.00.
- `docs/decisions.md` lists float arithmetic as a defect to revisit with finance.

## Lessons

- A clean replay proves equality only on the recorded inputs. For each threshold in the spec, add an input on the boundary.
- When the harness finds a root cause in one module, check the other modules for the same cause by hand.
- The mismatch count was small (37 of 597) and the inspected cases differed by one cent. That is the kind of change that passes code review and fails reconciliation.

## Related: the deliberate wrong-change tests

`tests/test_golden_master.py` applies four "proper fixes" to the final code and asserts the harness fails. Measured on the current golden master: inclusive tiers alter 52 transactions, stacking promos 167, free shipping on subtotal 8, dropping the extra kg 478.

# Postmortem 2: the replay was clean and the router was not safe

## Summary

The replay sends one order at a time. The API runs requests in threads. The legacy code keeps the current order in module globals, so two requests at once could mix: one order could get the lines of another, or its free shipping. Every test passed, because no test sent two requests at the same time.

ADR 001 had already named this risk ("the global state stays, so the service is not safe to run with concurrent requests"), and nobody turned the sentence into a test.

## Evidence

With 8 threads and a one microsecond thread switch interval, 3,948 of 11,940 legacy pricing calls returned a wrong answer. That setting makes the race frequent on purpose. It is not a rate to expect in production.

## What changed

- One lock around every call into the legacy code.
- `test_two_orders_never_mix_inside_the_legacy_globals` pauses one order at the dangerous point, so it does not depend on luck. It fails when the lock is removed.
- The same review found the switch file, rollback and shadow defects listed in ADR 002.

## Lessons

- A golden master proves the calculation. It says nothing about the service around it.
- A risk written in a design document needs a test or an owner.
