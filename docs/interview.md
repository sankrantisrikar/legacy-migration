# Interview notes

## The project in 30 seconds

An old order system has rules nobody remembers. I recorded its answers to 600 synthetic orders, rewrote pricing and shipping, and built a gate that refuses to switch over while any answer differs. Then I attacked the evidence: 100,000 generated orders, 112 automatic code changes, and rollbacks during traffic.

## Code paths to know by heart

| Path | What to be able to explain |
| --- | --- |
| `lma/harness.py`: `replay_each` | Why the legacy app is rerun first, and why rejected orders are skipped for pricing but not for validation |
| `lma/gate.py`: `cut_over` | The order of the checks, and the change id that stops a slow cutover from undoing a rollback |
| `lma/switches.py`: `_write`, `rollback` | Write to a temporary file, then `os.replace`. Why rollback goes ahead without the lock |
| `lma/adapters.py`: `LEGACY_LOCK` | Which global makes two shipping requests unsafe |
| `lma/shadow.py`: `submit`, `_compare` | What happens when the queue is full, and why the order is copied |
| `lma/mutation.py`: `_change`, `control` | Why the unchanged code must run first |
| `lma/explain.py`: `group_by_rule` | How a rule gets named, and when none is |

## Likely questions

**Why keep the bugs?** A migration that also changes behavior makes every mismatch ambiguous. Move first, then change one rule at a time with its owner.

**597 of 600. What about the other 3?** Legacy rejects them before pricing: one has no lines, one has quantity 0, one has quantity -1. The new validation rejects the same three. Validation matches on 600 of 600, pricing and shipping on 597 of 597.

**You wrote both sides. What does a match prove?** Less than it looks. The same blind spot could be in the code, the specs and the inputs. Generated orders and mutation testing reduce that risk. Only real traffic would remove it.

**Did the generated orders find anything?** No. The defects came from testing what the replay cannot see: threads, a damaged file, slow code and null fields.

**Why not use `Decimal`?** It is better arithmetic and different behavior. The first rewrite used it and changed 37 orders by about a cent.

**Is the approval secure?** No. It records a name, a time and a hash of the spec. Anyone who can run the CLI or write to the database file can add one.

**What does shadow mode cost?** About twice the median time per request in this setup, because it shares one Python process. A separate process would fix that.

**What happens if the new code crashes after cutover?** The caller gets an error. There is no automatic fallback. The fix is one rollback command.

**What would you do next?** Capture real requests, migrate tax, and run the shadow comparison in another process.

## Answer these three without help

1. Two requests arrive together, one for a 200.00 order and one for a 10.00 order. Trace exactly how the small one could get free shipping without the lock.
2. `migrate` starts, someone rolls back, and then `migrate` finishes. What would happen without the change id, and which line prevents it?
3. A mutant survives. How do you decide whether it is harmless or shows a gap in the inputs? Use one from `results/mutation.json`.

## Résumé bullets

- Built a legacy migration toolkit in Python that replays 600 recorded orders through old and new code, names the business rule behind each mismatch, and blocks cutover on any difference; confirmed agreement on 100,000 further generated synthetic orders.
- Found and fixed a race condition, unsafe rollback and blocking shadow mode in the first version; verified 24,000 simulated requests across 20 mid-traffic rollbacks with no wrong answers, and caught 106 of 112 automatic code mutations.
