"""FastAPI service. Run with: uvicorn lma.api:app"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException

from lma import adapters
from lma.modern.models import Order, PriceResult, ShipResult
from lma.modern.pricing import price_order
from lma.modern.shipping import quote_shipping
from lma.router import Router, load_switches

app = FastAPI(title="Legacy migration assistant", version="0.1.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "switches": load_switches(), "migrated": sorted(adapters.MODERN)}


@app.post("/modern/pricing", response_model=PriceResult)
def modern_pricing(order: Order) -> PriceResult:
    return price_order(order)


@app.post("/modern/shipping", response_model=ShipResult)
def modern_shipping(order: Order) -> ShipResult:
    return quote_shipping(order, price_order(order).gross)


@app.post("/route/{module}")
def route(module: str, order: Order) -> dict:
    """Strangler entry point. The per-module switch decides which code answers."""
    router = Router()
    try:
        result = router.handle(module, order.model_dump())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"module": module, "served_by": router.mode(module), "result": result,
            "shadow_differences": len(router.differences)}
