# Results and how they were measured

Every table on this page is generated from a file in `results/` by `scripts/tables.py`. `make lint` fails if a table and its file differ. CI reruns the replay, the generated orders and the mutation check and fails if a result changes. All orders are synthetic.

Run everything again with `make bench`. It takes under a minute.

## Do old and new code agree?

From `results/replay.json` and `results/generated.json`.

<!-- table:agreement -->
| Orders | Total | Rejected by both | Priced and compared | Differences |
| --- | --- | --- | --- | --- |
| Recorded (seed 42) | 600 | 3 | 597 | 0 |
| Generated, aimed at the limits | 50,000 | 1,453 | 48,547 | 0 |
| Generated, plain random | 50,000 | 0 | 50,000 | 0 |
<!-- end -->

The legacy answer comes from its real entry point, `process_order`. Validation is compared on every order. Pricing and shipping are compared when validation accepts the order.

The generated orders found no difference. With zero differences in 48,547 orders, a difference that affects more than about 1 in 16,000 orders *drawn from this generator* would probably have shown up (95% confidence, rule of three). That says nothing about orders the generator does not make.

How often the generated orders land exactly on a limit:

<!-- table:edges -->
| Orders that land on a limit | Aimed at the limits | Plain random |
| --- | --- | --- |
| gross exactly 150.00 | 2,084 | 0 |
| quantity exactly 10, 50 or 100 | 14,475 | 2,828 |
| rejected by validation | 1,453 | 0 |
| subtotal before the fee exactly 25.00 | 198 | 0 |
| weight exactly 30 kg | 349 | 2 |
| weight within float error of a whole kilogram | 4,971 | 1,011 |
<!-- end -->

A separate property test uses Hypothesis with its own generator: 2,000 orders with any text and full-precision numbers. It also found no difference.

## Would a mistake be noticed?

From `results/mutation.json`. `lma/mutation.py` makes one small mechanical change at a time to the new code: `>` becomes `>=`, `+` becomes `-`, a number or text changes slightly, a condition flips. Nobody picks the changes. The unchanged code goes through the same steps first and must match on every order set. If it does not, the check stops.

<!-- table:mutation -->
| Orders used for the comparison | Orders | Code changes caught | Seeds |
| --- | --- | --- | --- |
| Recording (baseline) | 600 | 106 of 112 | 1 |
| Plain random orders | 600 | 95 to 98 of 112 | 5 |
| Plain random orders | 5,000 | 98 to 100 of 112 | 5 |
| Orders aimed at the limits | 600 | 106 of 112 | 5 |
| Orders aimed at the limits | 5,000 | 106 of 112 | 5 |
<!-- end -->

- The 600 recorded orders catch as many changes as 5,000 orders aimed at the limits. The generated orders added no catch.
- Ordinary random orders miss some limits even with 5,000 orders. On the same changes, the recording caught 6 that plain orders (seed 1) missed, and the reverse never happened (exact McNemar test, p = 0.031).
- The recording was extended with boundary orders after the first postmortem, so this is not evidence that any 600 recorded orders would do as well.
- The mutation tool only makes single, small changes. A missing rule or a misunderstood requirement is not in this list.

The changes that no set caught:

<!-- table:survivors -->
| Change that was not caught | Why |
| --- | --- |
| `pricing.py:39: rate + promos[promo]  ->  rate - promos[promo]` | unreachable: rules never stack a promo with a volume discount (PRC-2) |
| `pricing.py:46: ''  ->  'X'` | no effect: 'X' is not a promo code either |
| `validation.py:11: 'VAL-1: the order has no lines'  ->  'VAL-1: the order has no linesX'` | reason text: legacy records no reason to compare with. A unit test checks the wording |
| `validation.py:12: 1  ->  2` | line number in the reason text. A unit test checks it |
| `validation.py:14: 'VAL-2: line '  ->  'VAL-2: line X'` | reason text: legacy records no reason to compare with. A unit test checks the wording |
| `validation.py:14: ' has quantity '  ->  ' has quantity X'` | reason text: legacy records no reason to compare with. A unit test checks the wording |
<!-- end -->

The reasons in this table were written by hand after reading each survivor.

## One wrong version of every rule

From `results/replay.json`. These were chosen by hand, so they are examples and not a measure of quality. The replay caught all of them.

<!-- table:wrong_rules -->
| Rule | Wrong version | Orders changed |
| --- | --- | --- |
| PRC-1 | Make the 10 and 50 unit tiers inclusive | 52 |
| PRC-2 | Add the promo on top of the volume discount | 167 |
| PRC-3 | Accept promo codes in any letter case | 46 |
| PRC-4 | Round once at the end, not on each line | 486 |
| PRC-5 | Round the loyalty discount to the nearest cent | 103 |
| PRC-6 | Charge the small order fee in every region | 26 |
| PRC-7 | Round half cents up exactly | 36 |
| PRC-8 | Round gross on each line | 16 |
| SHP-1 | Treat unknown methods as express | 96 |
| SHP-2 | Offer express in the north | 16 |
| SHP-3 | Decide free shipping after discounts | 8 |
| SHP-4 | Bill whole kilograms without the extra one | 478 |
| SHP-5 | Apply the express multiplier to heavy orders | 51 |
| SHP-6 | Skip the island surcharge on heavy orders | 32 |
| SHP-7 | Clean up the float weight before billing | 12 |
| VAL-1 | Accept an order with no lines | 1 |
| VAL-2 | Reject only negative quantities | 1 |
<!-- end -->

The panel names the broken rule by trying these same wrong versions, so it names them correctly by construction. Tests cover two harder cases: two rules broken at once are both named, and a mistake outside this list is reported as "no known rule".

## Speed and rollback

From `results/timing.json`.

<!-- table:environment -->
Measured 2026-12-23 at commit `30dbd60` on Apple M4, 10 cores, macOS-27.0.1, Python 3.13.5. Load average 2.9, 2.77, 3.08: the computer was shared with other work, so treat the times as approximate.
<!-- end -->

Five runs of 597 pricing requests per row, called in-process without HTTP. Cells show the median of the five runs, with the lowest and highest run in brackets.

<!-- table:router -->
| Router mode | Median, µs | 99th percentile, µs |
| --- | --- | --- |
| legacy | 38 (38 to 58) | 152 (91 to 257) |
| shadow | 83 (75 to 84) | 166 (112 to 372) |
| modern | 32 (31 to 32) | 44 (41 to 46) |
| shadow, new code 5 ms slower | 46 (46 to 47) | 83 (69 to 95) |
| inline shadow (first version), new code 5 ms slower | 6,416 (6,346 to 6,434) | 6,772 (6,693 to 11,180) |
<!-- end -->

- Shadow mode is not free. The comparison runs in the same Python process and competes for the interpreter, so the median request takes about twice as long as legacy alone.
- It does protect the caller from slow new code. In the first version the caller waited for it.
- The 5 ms delay is a sleep. New code that keeps the processor busy would slow callers more than this.

Rollback in the middle of simulated traffic:

<!-- table:rollback -->
| Rollback drills | Result |
| --- | --- |
| Drills, requests, threads | 20, 24,000, 4 |
| Answered by new code / old code | 12,312 / 11,688 |
| Wrong or failed answers | 0 |
| Requests that overlapped a rollback | 421 |
| Began after the rollback returned | 11,633 |
| Of those, answered by the new code | 0 |
| Time for the rollback call, median and maximum | 1.00 ms, 1.28 ms |
<!-- end -->

The drill calls the router from threads. Two tests repeat the check over HTTP against the real server, with old and new code returning recognisable values, so a mixed answer would be visible.
