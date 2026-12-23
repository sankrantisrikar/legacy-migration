# Legacy Migration

Replaces old business code one module at a time, and refuses to switch over while the new code gives even one different answer.

[![ci](https://github.com/sankrantisrikar/legacy-migration/actions/workflows/ci.yml/badge.svg)](https://github.com/sankrantisrikar/legacy-migration/actions/workflows/ci.yml)

![A replay matches 597 orders, a wrong discount rule is switched on, the replay finds 52 changed orders and names rule PRC-1, the cutover is refused, and the module is later rolled back during traffic](docs/media/demo.gif)

This is a real 85-second recording of the panel running locally ([video](docs/media/demo.mp4)). You can also [click through the recorded run](https://sankrantisrikar.github.io/legacy-migration/demo/). That page replays saved answers, and nothing is running behind it.

```bash
git clone https://github.com/sankrantisrikar/legacy-migration.git
cd legacy-migration
make demo
```

Needs Python 3.13 on macOS or Linux. No API key and no account. All orders are synthetic, the company is invented, and the cutover is simulated.

## The problem

A company depends on an old order system. Its authors have left, and it is full of odd rules: 10 units get no discount but 11 do, and a promo code can make an order more expensive. Customers may rely on them. A rewrite that looks correct can change thousands of invoices by a cent, and nobody notices until the accounts do not add up.

Reading both versions side by side is not enough. The first rewrite in this project looked right and changed 37 of 597 orders ([postmortem](docs/postmortem.md)).

## How it works

```mermaid
flowchart LR
    orders["600 synthetic orders"] --> old["Old code"]
    old --> recording["Recorded answers"]
    recording --> replay{"Replay:<br/>same answer?"}
    new["New code"] --> replay
    specs["Written rules<br/>PRC, SHP, VAL"] --> approval["Approval record"]
    replay --> gate{"Cutover gate"}
    approval --> gate
    gate -->|"both good"| switch["Switch per module"]
    gate -->|"anything else"| refused["Refused"]
    switch --> traffic["legacy, shadow or modern"]
```

- **Record.** The old code answers 600 orders. Those answers are the definition of correct, odd rules included.
- **Compare.** Every order runs through the new code. The panel shows the first different line of an order and the rule behind it.

![One order in the panel: old and new output line by line, the first difference marked and explained by rule PRC-1, and the cutover locked](docs/media/panel.png)

- **Approve.** A person records that they reviewed the written rules in [specs/](specs). Editing a spec cancels its approval.
- **Switch.** The server replays the orders itself before each cutover. Each module can run as `legacy`, `shadow` (old code answers, new code is compared in the background) or `modern`.
- **Roll back.** One command, with no approval and no replay.

The rule the design depends on: **the migration changes nothing. Fixes come later, one at a time.**

## Results

<!-- table:agreement -->
| Orders | Total | Rejected by both | Priced and compared | Differences |
| --- | --- | --- | --- | --- |
| Recorded (seed 42) | 600 | 3 | 597 | 0 |
| Generated, aimed at the limits | 50,000 | 1,453 | 48,547 | 0 |
| Generated, plain random | 50,000 | 0 | 50,000 | 0 |
<!-- end -->

The 3 recorded orders without a price are ORD-00041 (no lines), ORD-00042 (quantity 0) and ORD-00043 (quantity -1). Both versions reject them, so validation matches on all 600.

Would the comparison notice a mistake? A small tool made 112 automatic changes to the new code, one at a time:

<!-- table:mutation -->
| Orders used for the comparison | Orders | Code changes caught | Seeds |
| --- | --- | --- | --- |
| Recording (baseline) | 600 | 106 of 112 | 1 |
| Plain random orders | 600 | 95 to 98 of 112 | 5 |
| Plain random orders | 5,000 | 98 to 100 of 112 | 5 |
| Orders aimed at the limits | 600 | 106 of 112 | 5 |
| Orders aimed at the limits | 5,000 | 106 of 112 | 5 |
<!-- end -->

- The generated orders found no new difference, and they caught no change that the recording had missed.
- Plain random orders do worse, even with 5,000 of them, because they rarely land exactly on a limit.
- Six changes were caught by nothing. Two have no effect, and four only alter the wording of a rejection reason, which the old code never records.

Methods, timings and raw files: [docs/benchmarks.md](docs/benchmarks.md).

## What was tested

The automated tests include these attempts to break it:

| Attempt | Result |
| --- | --- |
| Two orders inside the old code at the same time | The first version mixed them up. Fixed with a lock. |
| Roll back while a request is running | That request finishes on the new code. The next one uses the old code. |
| Flip the switch 80 times while 6 clients send requests over HTTP | Every request got one consistent answer |
| Damage the switch file, or hold its lock forever | Every module uses the old code, and rollback still works |
| Roll back while a cutover is still checking | The rollback wins |
| New code in shadow mode that crashes, hangs, exits or edits its input | The caller's reply is identical, byte for byte |
| Approve the spec, load a wrong rule and ask for the cutover directly | Refused by the server |
| One wrong version of each of the 17 rules | All caught by the replay |

## Design trade-offs

| Choice | Gains | Costs |
| --- | --- | --- |
| Keep every odd rule at first | A mismatch always means a mistake | Known defects, such as money in binary floats, move to the new code |
| One lock around the old code | Correct answers under load | Old code handles one request at a time per process |
| Compare in a background thread | Slow or broken new code cannot delay or change a reply | The median request takes about twice as long, and comparisons are dropped when the queue is full |
| Name the rule by trying known mistakes | No hint about the change is needed | A new kind of mistake gets no name |
| Switches in one small file | Easy to read, and rollback has few parts that can fail | One computer only, and not for high traffic |

## Limitations

- **One author wrote the old code, its odd rules, the specs, the new code and the orders.** The same blind spot could be in all of them. Real recorded traffic would be much stronger evidence.
- The cutover is simulated. No production system has used this.
- The approval is a record, not access control. There is no login. Anyone who can run the command line or write to the database file can approve under any name.
- Only validation, pricing and shipping are migrated. Tax, stock and order status still run in the old code.
- After a cutover, an error in the new code reaches the caller. There is no automatic fallback.
- The gate tests the code in its own folder. It cannot know whether a running server has loaded that same version.
- The new code refuses two inputs that the old code partly accepts: fractional quantities and lines without a weight ([details](docs/decisions.md)).
- The optional LLM spec extractor has never been run.

## Commands

| Command | What it does |
| --- | --- |
| `make demo` | Opens the control panel on a free local port |
| `make test` | Runs every test. Browser tests are skipped if no browser is installed (`make browser` installs one) |
| `make bench` | Rebuilds the result files and tables |
| `make lint` | Checks style and that the tables match the results |
| `make record` | Records the video, screenshot and replay again |
| `python -m lma -h` | Command line: `replay`, `approve`, `migrate`, `rollback`, `status` and more. Run it with `.venv/bin/python` |

| Folder | Contents |
| --- | --- |
| `legacy/` | The old code. Never edited. |
| `lma/modern/` | The new code |
| `lma/` | Replay, gate, router, shadow mode, mutation check and panel |
| `specs/` | The reviewed rules |
| `data/`, `results/` | Recorded orders and measured results |
| `docs/` | [Decisions](docs/decisions.md), [runbook](docs/runbook.md), [postmortems](docs/postmortem.md), [discovery notes](docs/discovery.md), [interview notes](docs/interview.md) |

## Credits and license

Built by Srikar Sankranti with substantial help from Claude, Anthropic's AI model, which wrote much of the code, tests and documentation under my direction.

This repository was called `legacy-order-migration` before. The code is under the [MIT License](LICENSE).
