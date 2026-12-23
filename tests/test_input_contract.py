"""Where the input itself is unusual: what legacy does, and what the new code does."""
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from lma import adapters, harness, recorder
from lma.api import app
from lma.modern import service

ORDER = {"id": "T-1", "region": "SR", "cust_type": "STD", "promo": "", "ship": "STD",
         "lines": [{"sku": "A100", "qty": 2, "price": 9.99, "weight": 0.4}], "events": []}


def test_the_three_rejected_orders_are_rejected_by_both_for_the_same_reasons(records):
    rejected = [r for r in records if r["output"]["status"] == "REJECTED"]
    assert {r["input"]["id"]: service.validate(r["input"]) for r in rejected} == {
        "ORD-00041": ["VAL-1: the order has no lines"],
        "ORD-00042": ["VAL-2: line 1 has quantity 0"],
        "ORD-00043": ["VAL-2: line 2 has quantity -1"]}
    report = harness.replay(records)
    assert report.compared["validation"] == report.matches["validation"] == 600
    assert [r["id"] for r in report.rejections] == ["ORD-00041", "ORD-00042", "ORD-00043"]
    client = TestClient(app)
    for r in rejected:
        for path in ("/route/pricing", "/route/tax", "/modern/pricing", "/modern/shipping"):
            assert client.post(path, json=r["input"]).status_code == 422


@pytest.mark.parametrize("field", ["region", "cust_type", "promo", "ship"])
def test_null_text_fields_get_the_same_answer(field):
    order = {**ORDER, field: None}
    for module in ("pricing", "shipping"):
        assert adapters.MODERN[module](order) == adapters.LEGACY[module](order)


@pytest.mark.parametrize("field", ["cust_type", "promo", "ship", "events"])
def test_missing_optional_fields_get_the_same_answer(field):
    order = {k: v for k, v in ORDER.items() if k != field}
    for module in ("pricing", "shipping"):
        assert adapters.MODERN[module](order) == adapters.LEGACY[module](order)


def test_known_difference_fractional_quantity_is_refused_by_the_new_code():
    order = {**ORDER, "lines": [{**ORDER["lines"][0], "qty": 2.5}]}
    assert adapters.legacy_pricing(order)["gross"] == 24.98
    with pytest.raises(ValidationError):
        service.price(order)


def test_known_difference_missing_weight_is_refused_before_pricing():
    line = {k: v for k, v in ORDER["lines"][0].items() if k != "weight"}
    order = {**ORDER, "lines": [line]}
    assert adapters.legacy_pricing(order)["subtotal"] == 23.48   # legacy pricing never reads it
    with pytest.raises(KeyError):
        adapters.legacy_shipping(order)
    with pytest.raises(ValidationError):
        service.price(order)


def test_replay_counts_a_crash_in_the_new_code_as_a_mismatch(records):
    def crash(order):
        raise RuntimeError("boom")
    report = harness.replay(records[:5], {"pricing": crash})
    assert len(report.mismatches) == 5 and "boom" in report.mismatches[0]["modern"]["error"]


def test_an_empty_recording_is_not_a_pass():
    assert not harness.replay([]).ok


def test_replay_notices_a_changed_legacy_app(records, monkeypatch):
    monkeypatch.setattr(recorder.ordmgr, "PROMOS", {})
    assert harness.replay(records).legacy_drift > 0
