"""Migration control panel. Run with: python -m lma console

Everything runs on this computer. The orders are recorded synthetic orders, and the cutover moves
simulated traffic only. The page can load a deliberately wrong rule, which is compiled in memory.
"""
from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from lma import approvals, drill, explain, gate, harness, recorder, switches, variants, whatif
from lma.router import Router

STATIC = Path(__file__).resolve().parent / "static"
RESULTS = Path(__file__).resolve().parent.parent / "results"
MODULES = ("pricing", "shipping")
BATCH = 20   # orders per progress message


class Session:
    """The code being tested and what the last replay of it said."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.records = recorder.load()
        self.load(None)

    def load(self, change: str | None) -> None:
        """New code has proved nothing yet, so its results are cleared and traffic returns to legacy."""
        self.change = change
        self.code = whatif.build_wrong(change) if change else variants.build()
        self.mismatched: dict[str, int] | None = None
        for module in MODULES:
            switches.rollback(module)

    def modules(self) -> dict:
        routes = switches.load_switches()
        out = {}
        for module in MODULES:
            spec = approvals.get_status(module)
            out[module] = {"spec": spec["status"], "reviewer": spec["reviewer"], "approved_at": spec["changed_at"],
                           "route": routes.get(module, "legacy"),
                           "mismatched": None if self.mismatched is None else self.mismatched[module]}
        return out

    def state(self) -> dict:
        return {"change": self.change, "orders": len(self.records), "modules": self.modules()}


class ChangeRequest(BaseModel):
    change: str | None


class ApproveRequest(BaseModel):
    module: str
    by: str = Field(min_length=1, max_length=60, pattern=r"\S")


class ModuleRequest(BaseModel):
    module: str


app = FastAPI(title="Legacy migration control panel", docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
session = Session()


def known_module(module: str) -> str:
    if module not in MODULES:
        raise HTTPException(404, f"unknown module '{module}'")
    return module


def describe(mismatch: dict, rule: str, also: list[str]) -> dict:
    return {"id": mismatch["id"], "module": mismatch["module"], "rule": rule, "also": also,
            "order": mismatch["input"],
            "rows": explain.rows(mismatch["module"], mismatch["input"], mismatch["legacy"], mismatch["modern"])}


def matching_order(record: dict) -> dict:
    """Both outputs for one order, produced now by the loaded code."""
    order, out = record["input"], []
    for module in MODULES:
        old = record["output"][module]
        if old is not None:
            new = harness.run_safely(session.code.impls[module], order)
            out.append({"id": order["id"], "module": module, "rule": None, "also": [], "order": order,
                        "rows": explain.rows(module, order, old, new)})
    return {"id": order["id"], "comparisons": out}


@app.get("/api/start")
def start() -> dict:
    """What the page needs once: the wrong rules, the rule wording and the committed results."""
    results = {name: json.loads((RESULTS / f"{name}.json").read_text()) for name in ("generated", "mutation")}
    return {
        "changes": [{"name": name, "rule": wrong.rule, "module": wrong.module, "title": wrong.title,
                     "code": whatif.code_diff(name)} for name, wrong in whatif.WRONG_RULES.items()],
        "rules": explain.rule_texts(),
        "evidence": {"generated": sum(s["generated"] for s in results["generated"]["sets"]),
                     "generated_mismatches": sum(sum(s["mismatches"].values()) for s in results["generated"]["sets"]),
                     "mutants": results["mutation"]["mutants"],
                     "mutants_caught": results["mutation"]["sets"][0]["caught"][0]},
        "state": session.state()}


@app.post("/api/reset")
def reset() -> dict:
    """Back to the start: correct rules, no approvals, all traffic on legacy."""
    with session.lock:
        approvals.clear()
        session.load(None)
        return session.state()


@app.post("/api/change")
def change(request: ChangeRequest) -> dict:
    if request.change is not None and request.change not in whatif.WRONG_RULES:
        raise HTTPException(404, "unknown wrong rule")
    with session.lock:
        session.load(request.change)
        return session.state()


@app.post("/api/replay")
def replay() -> StreamingResponse:
    return StreamingResponse(replay_events(), media_type="application/x-ndjson")


def replay_events() -> Iterator[str]:
    """One JSON line per batch of orders as they are compared, then the grouped result."""
    with session.lock:
        code, report, started = session.code, harness.Report(), time.perf_counter()
        batch: list[str] = []
        for outcome in harness.replay_each(session.records, code.impls, report, code.validate):
            batch.append(outcome)
            if len(batch) == BATCH:
                yield json.dumps({"outcomes": batch}) + "\n"
                batch = []
        if batch:
            yield json.dumps({"outcomes": batch}) + "\n"
        seconds = time.perf_counter() - started
        # A validation mismatch counts against both modules, as it does at the gate.
        session.mismatched = {module: len(report.mismatched_ids(module) | report.mismatched_ids("validation"))
                              for module in MODULES}
        groups = [{"rule": group["rule"], "count": len(group["orders"]),
                   "orders": [describe(m, group["rule"], also) for m, also in group["orders"]]}
                  for group in explain.group_by_rule(report.mismatches)]
        yield json.dumps({"result": {
            "seconds": round(seconds, 3), "compared": report.compared, "matches": report.matches,
            "drift": report.legacy_drift, "groups": groups, "rejected": report.rejections,
            "sample": matching_order(session.records[0]), "state": session.state()}}) + "\n"


@app.get("/api/order/{order_id}")
def order(order_id: str) -> dict:
    for record in session.records:
        if record["input"]["id"] == order_id:
            return matching_order(record)
    raise HTTPException(404, "no such order")


@app.post("/api/approve")
def approve(request: ApproveRequest) -> dict:
    """Records who approved the spec. This is a record, not access control: there is no login."""
    approvals.set_status(known_module(request.module), "approved", request.by)
    return session.state()


@app.post("/api/cutover")
def cutover(request: ModuleRequest) -> JSONResponse:
    """Runs the same gate as `python -m lma migrate`, against the code loaded in the panel."""
    with session.lock:
        decision = gate.cut_over(known_module(request.module), "modern", session.code.impls, session.code.validate)
        body = {"module": request.module, "changed": decision.changed, "reasons": decision.reasons,
                "state": session.state()}
    return JSONResponse(body, status_code=200 if decision.changed else 409)


@app.post("/api/drill")
def rollback_drill(request: ModuleRequest) -> dict:
    """Simulated traffic with a rollback in the middle. Needs a module that was cut over."""
    with session.lock:
        module = known_module(request.module)
        if switches.load_switches().get(module) != "modern":
            raise HTTPException(409, f"{module} is not cut over, so there is nothing to roll back")
        outcome = drill.rollback_during_traffic(Router(modern=session.code.impls), module, session.records)
        return {**outcome, "state": session.state()}


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
