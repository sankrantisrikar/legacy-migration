# Reviewed spec: validation

Legacy source: `legacy/ordmgr.py`, inline in `process_order`.
Modern code: `lma/modern/validation.py`. Each rule id below is cited there.

Validation has no switch of its own. The API checks every order with the modern rules before the router picks old or new code, and the replay compares the decision on every recorded order.

The legacy app records only the status REJECTED and no reason. The reasons in the new code come from the two conditions in the legacy source.

## Rules

- **VAL-1** An order with no lines is rejected. Legacy `process_order` lines 280 to 281. Decision: preserve.
- **VAL-2** An order with any quantity of zero or less is rejected as a whole, even when its other lines are valid. Legacy `process_order` lines 282 to 284. Decision: preserve.

## Not checked by legacy, and still not checked

- Negative prices, negative weights and unknown SKUs are accepted and priced.
