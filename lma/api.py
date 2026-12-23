"""FastAPI service. Run with: uvicorn lma.api:app"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException

from lma import adapters
from lma.approvals import state_dir
from lma.modern.models import Order, PriceResult, ShipResult
from lma.modern.pricing import price_order
from lma.modern.shipping import quote_shipping
from lma.modern.validation import rejection_reasons
from lma.router import Router
from lma.shadow import ShadowRunner
from lma.switches import load_switches

app = FastAPI(title="Legacy migration", version="0.2.0")
router = Router(shadow=ShadowRunner(state_dir() / "shadow.jsonl"))


def refuse_invalid(order: Order) -> None:
    """Same decision as the legacy process_order, whichever code prices the order."""
    reasons = rejection_reasons(order)
    if reasons:
        raise HTTPException(status_code=422, detail=reasons)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "switches": load_switches(), "migrated": sorted(adapters.MODERN)}


@app.get("/shadow")
def shadow() -> dict:
    """What the background comparison has seen since this process started."""
    return {**router.shadow.summary(), "latest": list(router.shadow.differences)[-20:]}


@app.post("/modern/pricing", response_model=PriceResult)
def modern_pricing(order: Order) -> PriceResult:
    refuse_invalid(order)
    return price_order(order)


@app.post("/modern/shipping", response_model=ShipResult)
def modern_shipping(order: Order) -> ShipResult:
    refuse_invalid(order)
    return quote_shipping(order, price_order(order).gross)


@app.post("/route/{module}")
def route(module: str, order: Order) -> dict:
    """Strangler entry point. The per-module switch decides which code answers.

    The reply never mentions shadow mode, so it is the same with shadow on or off.
    """
    if module not in router.legacy:
        raise HTTPException(status_code=404, detail=f"unknown module '{module}'")
    refuse_invalid(order)
    answer = router.answer(module, order.model_dump())
    return {"module": module, "served_by": answer.served_by, "result": answer.result}
