# Runbook

Commands run from the project root. Module names: pricing, shipping, tax, inventory, status.

## Migrate the next module (example: tax)

1. Check the golden master covers the module. `data/golden_master.jsonl` must hold the module's output for each order. For tax the legacy output is one number, `tax`. The harness expects a dict per module and skips orders where the recorded value is null, so first change the recorder to store `{"tax": value}` for priced orders and null for rejected ones. This step is not yet done.
2. Add boundary orders to `lma/generator.py` for every threshold you can see in the code (for tax: subtotal exactly 500 in region "EA", region "WE" with paid shipping, an unknown region). Run `python -m lma record`. Commit the new golden master in its own commit.
3. Run `python -m lma extract tax`. Read `specs/tax.draft.md`. Work through the reviewer checklist line by line.
4. Write `specs/tax.md` with numbered rules (TAX-1, TAX-2 and so on). Each rule names the legacy function and lines. Mark each quirk "preserve" or "fix". Default is preserve.
5. Get the spec approved by the rule owner: `python -m lma approve tax --by "<name>"`. Use `reject` with `--note` if it is not ready.
6. Write `lma/modern/tax.py` as a pure typed function. Cite the rule id next to each quirk. Do not read or write globals.
7. Register it in `lma/adapters.py` (`MODERN["tax"] = modern_tax`).
8. Run `python -m lma replay`. Fix the new code until mismatches are 0. If a mismatch shows a rule the spec does not have, add the rule and get the spec approved again. Editing the spec voids the old approval.
9. Add one wrong version of each rule to `lma/whatif.py`. A test fails while any rule in a spec has none. Then run `python -m lma.evidence mutation` and read every survivor.
10. Run `python -m lma migrate tax --mode shadow`. Watch `GET /shadow` and `state/shadow.jsonl` for the agreed period. Check `dropped` too: a dropped comparison proves nothing.
11. Run `python -m lma migrate tax --mode modern`.
12. Check `python -m lma status`.

## Read a mismatch report

`python -m lma replay --report reports/mismatches.jsonl` writes one JSON line per mismatch:

- `id`: the order id.
- `module`: which module differs.
- `fields`: paths of the fields that differ, for example `lines[0].net` or `cost`.
- `input`: the full order, ready to replay by hand.
- `legacy` and `modern`: both outputs.

How to work through it:

1. Group by `fields`. A hundred mismatches usually have two or three causes.
2. Take the smallest input in a group (one line, no promo). Compute the expected value by hand from the spec.
3. If only cents differ, suspect a rounding step or float arithmetic (PRC-4, PRC-5, PRC-7).
4. If the difference is a whole discount or fee, look for a boundary (`>` against `>=`) or a special value (region, tier, promo).
5. If `legacy re-run differs from recording` is above 0, stop. Someone changed the legacy code or the recording. Fix that first.
6. The legacy output is right by definition during migration. Change the new code or the spec, never the golden master, unless the owner approved a behavior change.

## Roll a module back to legacy

```
python -m lma rollback pricing
python -m lma status
```

Rollback needs no approval and no replay. It takes effect on the next request, because the router reads the switch file each time. A request already running keeps the code it started with.

It also works when the switch file is damaged, when another process is stuck holding the writer lock (after 2 seconds), and while a `migrate` is still checking. It cannot work if the state folder is not writable, for example on a full disk. In that case delete `state/routing.json`: without it every module uses legacy.

If the new code raises an error after cutover, the caller gets an error. There is no automatic fallback. Roll back. Then open an incident note with the order ids involved and add those orders to the generator as fixed cases.

## Shadow mode logs differences in production

Shadow mode returns the legacy result, so customers are not affected. Treat each difference as a missing test case.

1. Do not cut over. Leave the module in shadow.
2. Pull the entries from the shadow log (JSON lines with `module`, `id`, `fields`, `input`, `legacy`, `modern`). An entry with `fields` equal to `["<exception>"]` means the new code crashed.
3. Replay one `input` locally through both adapters to confirm it reproduces.
4. Add the input to the generator as a fixed boundary case and re-record. The replay should now fail in CI.
5. Fix the new code, or add the missing rule to the spec and get it approved again.
6. Restart the shadow period from zero after the fix.

This procedure has only been exercised with injected faults in `tests/test_shadow.py`. There is no production system behind this project.

## Exit codes of `migrate`

0: the switch changed. 1: the replay found a difference. 2: refused for another reason, such as a missing approval or a rollback that happened during the checks.
