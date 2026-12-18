# Legacy migration assistant

A small, working example of moving a risky legacy app to a modern service one module at a time, without changing behavior.

Everything here is synthetic. The company ("Brindlewick Supply Co.") is invented. The legacy app was written for this project, in a deliberately old style, with quirks planted on purpose. No real customer system or data is involved.

## The scenario

An order-management app has no original developers left and thin documentation. Every change is risky because nobody knows which odd behaviors customers depend on. The team wants to move it to a modern service module by module, and prove at each step that nothing changed.

## The migration workflow

1. **Record.** Generate 600 seeded orders and run them through the legacy app. Store inputs and outputs as the golden master (`data/golden_master.jsonl`).
2. **Extract.** Run the static extractor on one module. It lists functions, inputs, constants, conditions, rounding steps and global state, and writes a draft spec with a reviewer checklist (`specs/<module>.draft.md`).
3. **Review.** A person turns the draft into numbered rules in `specs/<module>.md` and marks each quirk as preserve or fix.
4. **Approve.** `python -m lma approve <module> --by <name>` stores the decision, the reviewer and a hash of the spec in SQLite. Editing the spec afterwards voids the approval.
5. **Rewrite.** Write the module as typed pure functions. Each quirk carries a comment with its rule id.
6. **Replay.** `python -m lma replay` compares old and new on every recorded transaction. Any mismatch gives exit code 1.
7. **Migrate.** `python -m lma migrate <module> --mode shadow` refuses unless the spec is approved and the replay is clean. Shadow mode calls both, returns the legacy result and logs differences.
8. **Cut over or roll back.** `migrate --mode modern` sends traffic to the new code. `rollback <module>` sends it back and is never blocked.

## Architecture sketch

```
orders (seeded generator) --> legacy/ordmgr.py --> data/golden_master.jsonl
                                    |                        |
                         ast static extractor                |
                         (LLM adapter optional)              |
                                    v                        v
                         specs/<module>.draft.md     lma/harness.py  <-- lma/modern/*.py
                                    |                 (old vs new, exit 1 on mismatch)
                              human review
                                    v
                         specs/<module>.md --> approval store (SQLite, who and when)
                                    |
                                    v
        python -m lma migrate   (needs approved spec AND clean replay)
                                    |
                                    v
        lma/router.py   per-module switch: legacy | shadow | modern
              |                 |                    |
        legacy code     both, return legacy,    modern code
                        log differences
                                    ^
        lma/api.py (FastAPI): POST /route/{module}, POST /modern/pricing, POST /modern/shipping
```

## Run it in 5 commands

```
pip install -r requirements.txt
python -m lma record                      # rebuild the golden master (seed 42, 600 orders)
python -m lma extract pricing             # draft spec from static analysis
python -m lma approve pricing --by "your name" && python -m lma migrate pricing --mode shadow
python -m pytest -q && python -m lma replay
```

Approval state is local (`state/approvals.db`, not committed). A fresh checkout shows every spec as draft until someone approves it. The replay and the tests do not need an approval. Only `migrate` does.

Other commands: `python -m lma status`, `python -m lma rollback pricing`, `python -m lma replay --wrong-change inclusive_tiers`, `python -m lma where "free shipping"`, `uvicorn lma.api:app`.

## Measured results

All numbers below come from runs in the build environment (Python 3.13, Linux).

| Check | Result |
| --- | --- |
| Transactions in the golden master | 600 (seed 42) |
| Rejected by legacy validation before pricing runs (skipped) | 3 |
| Pricing: compared / matches / mismatches | 597 / 597 / 0 |
| Shipping: compared / matches / mismatches | 597 / 597 / 0 |
| Legacy re-run differs from its own recording | 0 |
| pytest | 23 passed |
| LLM extractor | not yet run (no API key in the build environment) |
| Docker image build | not yet run (no Docker daemon) |
| GitHub Actions workflow | not yet run (never pushed) |

The harness as a safety net. Each row is a deliberate wrong change that "fixes" a quirk properly. The harness caught every one (`python -m lma replay --wrong-change <name>`, exit code 1):

| Wrong change | Rule | Transactions altered (of 597) |
| --- | --- | --- |
| `inclusive_tiers`: make the 10 and 50 unit tiers inclusive | PRC-1 | 52 |
| `stack_promo`: add promo on top of volume discount | PRC-2 | 167 |
| `free_ship_on_subtotal`: free shipping on discounted subtotal | SHP-3 | 8 |
| `bill_exact_kg`: drop the extra billable kg | SHP-4 | 478 (207 change the cost, the rest only the reported kg) |

These counts describe the synthetic order mix, which is weighted toward edge cases. They say nothing about a real order book.

## Quirks found and how each was preserved

| Id | Quirk in the legacy code | How the new code keeps it |
| --- | --- | --- |
| PRC-1 | Volume tiers use `qty > 10` and `qty > 50` but `qty >= 100`. Qty 10 gets 0%, qty 50 gets 5%. | Tier table with an explicit inclusive flag per tier. |
| PRC-2 | A valid promo code replaces the volume discount, even a larger one. | `promo_stacks_with_volume = False` in `PricingRules`. |
| PRC-3 | Promo code is trimmed but case-sensitive. "save10" is ignored silently. | Same trim, exact match. |
| PRC-4 | Discount and net are rounded per line before summing. | Same rounding step per line. |
| PRC-5 | Loyalty amount is truncated, not rounded. "gold" in lower case gets nothing. | `truncate_cents`, exact tier match. |
| PRC-6 | Small order fee below 25.00, never in region "IS". | `fee_exempt_regions = ("IS",)`. |
| PRC-7 | Money is binary float, rounded with `int(x * 100 + 0.5)`. Some half cents round down. | `lma/modern/money.py` repeats the float steps. Not planned, found by the harness. |
| SHP-1 | Unknown shipping method is treated as standard. | Same fallback. |
| SHP-2 | Express in region "NR" is silently downgraded to standard. | `no_express_regions = ("NR",)`. |
| SHP-3 | Free shipping is decided on gross before discounts, read from a global set by pricing. | Gross is an explicit function argument. |
| SHP-4 | Billable kg is `int(weight) + 1`. Exactly 2.0 kg bills as 3. | `extra_billable_kg = 1`. |
| SHP-5 | Over 30 kg costs a flat 55.00, so express loses its multiplier. | Same branch order. |
| SHP-6 | Region "IS" adds 12.00, also on the flat rate, and is never free. | Same order of steps. |
| SHP-7 | Weight is a float running sum. 100 x 0.57 kg bills as 57 kg, not 58. | Same float sum. Not planned, found by the harness. |

Full wording and legacy line numbers are in `specs/pricing.md` and `specs/shipping.md`.

Quirks seen in modules that are NOT migrated yet (tax, inventory, status) and have no reviewed spec: tax in region "WE" includes shipping, tax in "EA" halves the rate above 500, tax is truncated, a short order keeps the lines it did reserve, and cancelling a paid order does not release stock.

## Code search

`python -m lma where "<question>"` runs a small TF-IDF search, written in plain Python, over the legacy functions and the reviewed spec rules. There is no vector store and no embedding model. It works on keyword overlap, so it finds rules well once a reviewed spec exists and finds raw legacy code poorly, because the legacy code has few words in it.

## Known limitations

- The golden master is only as good as the recorded inputs. The first recording missed a float edge case in shipping (see `docs/postmortem.md`). Real traffic capture would be needed in a real migration.
- Only pricing and shipping are migrated. Tax, inventory and status still run in legacy code.
- Inventory and status are stateful. The harness replays them in order for the legacy drift check, but there is no modern version to compare.
- The reviewed specs were written by the same author who wrote the legacy app. A real reviewer would not know the planted quirks in advance.
- Spec approvals in this repo are made by whoever runs the CLI. There is no login or role check.
- The LLM extractor, the Dockerfile and the CI workflow are untested.
- The router reads its switches from a JSON file on each request. That is fine for a demo and not for high traffic.
- Float money is preserved on purpose (PRC-7). It is a known defect to fix later, with business sign-off.

## What to build next

1. Migrate tax as the third module, using `docs/runbook.md`.
2. Run the LLM extractor on one module and compare its rules with the hand-written spec.
3. Capture real request and response pairs in shadow mode and add them to the golden master.
4. A stateful harness for inventory and status that compares state after each step.
5. A per-quirk "fix" workflow: change the rule, show the affected transactions, get sign-off, re-record.

## Documents

- `docs/discovery.md`: stakeholders, fears, success metrics, assumptions.
- `docs/decisions.md`: why the strangler pattern, and who decides on each quirk.
- `docs/runbook.md`: migrate the next module, read a mismatch report, roll back.
- `docs/postmortem.md`: the mismatch the harness caught in the first rewrite.
