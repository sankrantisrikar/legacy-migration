# Discovery notes

**This is a synthetic scenario.** The company, the roles and the legacy app were invented for this portfolio project. The legacy code in `legacy/ordmgr.py` was written for the project. No real customer, user or interview is behind these notes. The roles below are assumptions about who would be involved in a migration like this.

## The situation

"Brindlewick Supply Co." (invented) runs its orders through one old Python module. The people who wrote it have left. The only documentation is a revision list at the top of the file. One comment reads "DO NOT TOUCH ship_cost WITHOUT ASKING WAREHOUSE".

## Stakeholders and what they fear (assumed roles)

| Role | What they care about | What they fear |
| --- | --- | --- |
| Finance | Invoices that match what was quoted | A one cent change on thousands of invoices, and the reconciliation work after |
| Customer service | No surprise price changes | Customers calling because a discount they always got is gone |
| Warehouse and shipping | Shipping charges that cover carrier cost | Free shipping given by mistake, or heavy parcels billed too low |
| Engineering team | Being able to change the system safely | A big rewrite that fails in production with no way back |
| Engineering manager | Steady, visible progress | A migration that takes a year and delivers nothing until the end |
| Business owner of pricing | Deciding which odd rules are policy | Engineers "fixing" a rule that was a deliberate deal |

## Success metrics

Targets for the project, with what this build can and cannot show.

| Metric | Target | Status in this build |
| --- | --- | --- |
| Golden-master mismatches for a module before cut-over | 0 | Measured: 0 of 597 for pricing, 0 of 597 for shipping. See `docs/benchmarks.md` for generated orders |
| Modules with an approved spec before migration | 100% of migrated modules | Enforced by the `migrate` command and by a test |
| Shadow-mode differences before cut-over | 0 over an agreed period | Not measured: there is no production traffic |
| Time to roll a module back | One command | `python -m lma rollback <module>`, tested |
| Behavior changes shipped without sign-off | 0 | Enforced by the replay in CI |

## Assumptions

- Module outputs depend only on the order, except for inventory and status, which depend on earlier orders.
- Pricing and shipping can be called on their own. In the legacy code shipping secretly needs pricing to run first (it reads a global). The adapter handles that.
- The recorded orders cover the cases that matter. This was false once during the build. See `docs/postmortem.md`.
- A person with authority over each rule exists and can be reached. In this synthetic build nobody plays that part, so every quirk is preserved by default.
- Money stays in the legacy float format until finance agrees to change it.

## Open questions for a real engagement

- Which quirks are policy and which are bugs? Who signs each one?
- Can real request and response pairs be captured, and for how long must they be kept?
- Are there batch jobs or reports that read the legacy globals directly?
