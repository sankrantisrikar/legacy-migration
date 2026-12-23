"""The one gate in front of every cutover. The command line and the control panel both use it."""
from __future__ import annotations

from dataclasses import dataclass

from lma import approvals, harness, recorder, switches
from lma.adapters import MODERN, Impl
from lma.modern import service


@dataclass(frozen=True)
class Decision:
    changed: bool
    reasons: tuple[str, ...] = ()
    reviewer: str | None = None
    report: harness.Report | None = None


def cut_over(module: str, mode: str, impls: dict[str, Impl] = MODERN,
             validate: harness.Validator = service.validate) -> Decision:
    """Replay now, check the approval, and change the switch only if both are good."""
    change_before = switches.change_id(module)
    if module not in impls:
        return Decision(False, (f"no modern implementation registered for '{module}'",))
    reasons = []
    report = harness.replay(recorder.load(), {module: impls[module]}, validate)
    if not report.ok:
        orders = len(report.mismatched_ids())
        reasons.append(f"the replay found {orders} orders with a different answer"
                       if orders else "the legacy code no longer reproduces its own recording")
    info = approvals.get_status(module)   # read last, so an edit during the replay is seen
    if info["status"] != "approved":
        reasons.append(f"the spec for '{module}' is '{info['status']}', not approved")
    if not reasons and not switches.set_if_unchanged(module, mode, change_before):
        reasons.append("the switch changed while the checks were running")
    return Decision(not reasons, tuple(reasons), info["reviewer"], report)
