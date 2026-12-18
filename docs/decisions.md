# ADR 001: How to migrate the order-management app

Status: accepted for this project. Context is a synthetic scenario (see `docs/discovery.md`).

## Context

The legacy app works, but nobody can change it with confidence. It has global state, hidden coupling between pricing and shipping, and undocumented rules. The goal is a modern service with the same behavior.

## Options

### A. Big-bang rewrite

Read the old code, write a new system, switch over on one date.

- For: one clean design, no period of running two systems.
- Against: every undocumented rule must be found by reading. All risk lands on one day. Rollback means switching everything back. No value is delivered until the end.

### B. Strangler pattern, module by module, with golden-master tests

Record what the old code does. Move one module at a time behind a router. Prove equality on the recording, then in shadow mode, then cut over.

- For: each step is small and can be reversed with one switch. Behavior is checked by replay, not by reading alone. Quirks surface as mismatches. Progress is visible per module.
- Against: two code paths live side by side for a while. The router and harness are extra code. The proof is only as strong as the recorded inputs. Quirks, including bad ones, are copied into the new code at first.

### C. Wrap the legacy code behind an API and leave it

Put a FastAPI layer in front of the old functions and stop there.

- For: cheapest and fastest. Callers get a clean interface.
- Against: the risk stays. The global state stays, so the service is not safe to run with concurrent requests. Nobody understands the rules any better than before.

## Decision

Option B. The main fear in discovery is silent behavior change, and B is the only option that measures it. Option C is used as a stepping stone inside B: the adapters in `lma/adapters.py` wrap the legacy functions so the router can call them.

## Consequences

- No module moves without an approved spec and a clean replay. The `migrate` command enforces both.
- The first version of each new module copies the legacy behavior exactly, including float money.
- Rollback is a switch per module and is never gated.

## Evidence from this build

- The harness caught 37 mismatches out of 597 in the first pricing rewrite, which looked correct on reading. See `docs/postmortem.md`.
- Four deliberate "proper fixes" were each caught, altering between 8 and 478 of 597 transactions.

## What to revisit

- When real traffic is available, replace or extend the synthetic golden master.
- Once all modules are migrated, remove the router and the legacy code.
- Float money (PRC-7, SHP-7). Moving to decimal changes results on half-cent cases. That needs a finance decision and a re-recorded golden master.
- If a module turns out to be stateful in ways the replay cannot cover, it needs a different harness before it moves.

## Preserve or fix each quirk, and who decides

Rule: **the migration preserves everything. Fixes are separate changes, made after cut-over, with a named owner.** Mixing a migration with a behavior change makes a mismatch impossible to interpret.

Engineering proposes. The business owner of the rule decides. The decision is recorded in the spec and approved through the CLI. In this synthetic build no owner exists, so the column below is a recommendation and nothing has been signed off.

| Quirk | Recommendation | Why | Who should decide |
| --- | --- | --- | --- |
| PRC-1 tier boundary at 10 and 50 | Preserve now, raise for a fix | Looks like an off-by-one, but customers may have priced around it | Pricing owner |
| PRC-2 promo replaces volume discount | Preserve, ask | Can make a promo code worse than no code. May be a margin rule | Pricing owner and marketing |
| PRC-3 case-sensitive promo codes | Fix later | Almost surely unintended, low risk to fix | Marketing |
| PRC-4, PRC-5 rounding per line, truncated loyalty | Preserve | Changes invoice cents. Finance must agree | Finance |
| PRC-6 no small order fee for "IS" | Preserve | Tied to ticket 4471 in the file header, so probably deliberate | Pricing owner |
| PRC-7, SHP-7 float arithmetic | Preserve now, plan a fix | A defect, but fixing it changes results | Finance and engineering |
| SHP-1 unknown method becomes standard | Fix later | Should be a validation error | Engineering and warehouse |
| SHP-2 silent express downgrade in "NR" | Preserve, ask | The customer is not told. Might need a message, not a rule change | Warehouse and customer service |
| SHP-3 free shipping on gross | Preserve, ask | Costs money on discounted orders, but may be the advertised promise | Warehouse and marketing |
| SHP-4 extra billable kg | Preserve | Could be a packaging allowance | Warehouse |
| SHP-5 flat rate removes express multiplier | Preserve, ask | Heavy express is underpriced | Warehouse |
| SHP-6 island surcharge | Preserve | Matches the island special case elsewhere | Warehouse |
