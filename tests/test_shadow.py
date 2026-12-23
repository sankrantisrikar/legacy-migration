"""Shadow mode must not change what the caller receives, whatever the new code does."""
import copy
import threading
import time

import pytest
from fastapi.testclient import TestClient

from lma import adapters, api, switches
from lma.router import Router
from lma.shadow import ShadowRunner

ORDER = {"id": "T-1", "region": "SR", "cust_type": "GOLD", "promo": "SAVE10", "ship": "EXP",
         "lines": [{"sku": "A100", "qty": 11, "price": 9.99, "weight": 0.4}], "events": []}


def raises(order):
    raise RuntimeError("boom")


def exits(order):
    raise SystemExit(1)


def returns_nonsense(order):
    return None


def changes_its_input(order):
    order["lines"].clear()
    order["region"] = "XX"
    return {}


@pytest.mark.parametrize("bad_code", [raises, exits, returns_nonsense, changes_its_input])
def test_reply_is_byte_identical_with_shadow_on(monkeypatch, bad_code):
    client = TestClient(api.app)
    monkeypatch.setattr(api.router, "modern", {"pricing": bad_code})
    monkeypatch.setattr(api.router, "shadow", ShadowRunner())
    plain = client.post("/route/pricing", json=ORDER)
    switches.set_switch("pricing", "shadow")
    shadowed = client.post("/route/pricing", json=ORDER)
    assert (shadowed.status_code, shadowed.content) == (plain.status_code, plain.content) == (200, plain.content)
    assert api.router.shadow.drain()
    assert api.router.shadow.summary()["different"] == 1
    assert client.get("/shadow").json()["latest"][0]["input"]["region"] == "SR"   # the order as received


def test_new_code_cannot_change_the_callers_order_or_answer():
    r = Router({"pricing": "shadow"}, modern={"pricing": changes_its_input})
    order = copy.deepcopy(ORDER)
    answer = r.handle("pricing", order)
    assert r.shadow.drain()
    assert order == ORDER and answer == adapters.legacy_pricing(ORDER)


def test_slow_or_stuck_new_code_does_not_delay_the_caller():
    release = threading.Event()
    r = Router({"pricing": "shadow"}, modern={"pricing": lambda order: release.wait(10)},
               shadow=ShadowRunner(max_waiting=3))
    started = time.monotonic()
    answers = [r.handle("pricing", ORDER) for _ in range(20)]
    elapsed = time.monotonic() - started
    release.set()
    assert answers == [adapters.legacy_pricing(ORDER)] * 20
    assert elapsed < 1.0                       # waiting inline would take 200 s
    assert r.shadow.drain()
    seen = r.shadow.summary()
    assert seen["dropped"] >= 16 and seen["compared"] + seen["dropped"] == 20   # drops are counted


def test_a_log_that_cannot_be_written_is_counted_and_hidden_from_the_caller(tmp_path):
    r = Router({"pricing": "shadow"}, modern={"pricing": raises},
               shadow=ShadowRunner(tmp_path / "missing" / "shadow.jsonl"))
    assert r.handle("pricing", ORDER) == adapters.legacy_pricing(ORDER)
    assert r.shadow.drain()
    assert r.shadow.summary()["log_failures"] == 1


def test_matching_code_reports_no_difference():
    r = Router({"pricing": "shadow", "shipping": "shadow"})
    for module in ("pricing", "shipping"):
        r.handle(module, ORDER)
    assert r.shadow.drain()
    assert r.shadow.summary() == {"compared": 2, "different": 0, "dropped": 0, "waiting": 0, "log_failures": 0}
