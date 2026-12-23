import json

from fastapi.testclient import TestClient

from lma import adapters, router, switches
from lma.api import app
from lma.extract.static_extractor import StaticExtractor, collect_facts
from lma.shadow import ShadowRunner

ORDER = {"id": "T-1", "region": "SR", "cust_type": "GOLD", "promo": "SAVE10", "ship": "EXP",
         "lines": [{"sku": "A100", "qty": 11, "price": 9.99, "weight": 0.4}], "events": []}


def spies():
    calls = []
    legacy = {m: (lambda o, m=m: calls.append(("legacy", m)) or {"v": 1})
              for m in ("pricing", "shipping", "tax")}
    modern = {m: (lambda o, m=m: calls.append(("modern", m)) or {"v": 1})
              for m in ("pricing", "shipping")}
    return calls, legacy, modern


def test_router_honors_the_per_module_switch():
    calls, legacy, modern = spies()
    r = router.Router({"pricing": "modern", "tax": "modern"}, legacy, modern)
    r.handle("pricing", ORDER)
    r.handle("shipping", ORDER)     # no switch set, so legacy
    r.handle("tax", ORDER)          # no modern code, so legacy whatever the switch says
    assert calls == [("modern", "pricing"), ("legacy", "shipping"), ("legacy", "tax")]


def test_shadow_mode_returns_legacy_and_logs_an_injected_difference(tmp_path):
    def broken_pricing(order):
        result = adapters.service.price(order)
        result["subtotal"] += 0.01
        return result

    log_file = tmp_path / "shadow.jsonl"
    r = router.Router({"pricing": "shadow", "shipping": "shadow"}, adapters.LEGACY,
                      {"pricing": broken_pricing, "shipping": adapters.service.ship},
                      ShadowRunner(log_file))
    assert r.handle("pricing", ORDER) == adapters.legacy_pricing(ORDER)
    assert r.handle("shipping", ORDER) == adapters.legacy_shipping(ORDER)
    assert r.shadow.drain()
    assert len(r.shadow.differences) == 1                    # shipping agreed, pricing did not
    entry = json.loads(log_file.read_text().splitlines()[0])
    assert (entry["module"], entry["id"], entry["fields"]) == ("pricing", "T-1", ["subtotal"])


def test_shadow_mode_survives_a_crash_in_the_new_code():
    def crash(order):
        raise RuntimeError("boom")

    r = router.Router({"pricing": "shadow"}, adapters.LEGACY, {"pricing": crash})
    assert r.handle("pricing", ORDER) == adapters.legacy_pricing(ORDER)
    assert r.shadow.drain()
    assert r.shadow.differences[0]["fields"] == ["<exception>"]


def test_api_serves_modern_modules_and_routes_the_rest_to_legacy():
    client = TestClient(app)
    assert client.post("/modern/pricing", json=ORDER).json() == adapters.legacy_pricing(ORDER)
    assert client.post("/modern/shipping", json=ORDER).json() == adapters.legacy_shipping(ORDER)
    routed = client.post("/route/tax", json=ORDER).json()
    assert routed["served_by"] == "legacy" and routed["result"] == adapters.legacy_tax(ORDER)
    switches.set_switch("pricing", "modern")
    assert client.post("/route/pricing", json=ORDER).json()["served_by"] == "modern"
    assert client.post("/route/nope", json=ORDER).status_code == 404


def test_static_extractor_finds_thresholds_and_hidden_inputs():
    price_line = collect_facts("pricing")["functions"][0]
    assert {"qty > 10", "qty > 50", "qty >= 100"} <= {c["test"] for c in price_line["conditions"]}
    assert "10" in {value for _, value in price_line["constants"]}
    draft = StaticExtractor().extract("shipping")
    assert "reads global `g_gross`, written by" in draft and "- [ ]" in draft


def test_code_search_points_at_the_rule_and_the_legacy_function():
    from lma.search import search
    assert search("free shipping gross")[0]["where"].startswith("specs/shipping.md")
    assert any("ship_cost()" in h["where"] for h in search("kg weight EXP", top=3))


def test_llm_extractor_refuses_without_a_key(monkeypatch):
    import pytest

    from lma.extract.llm_extractor import LLMExtractor
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("MODEL", raising=False)
    extractor = LLMExtractor()
    assert extractor.model == "claude-haiku-5-5"
    with pytest.raises(RuntimeError):
        extractor.extract("pricing")
