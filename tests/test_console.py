"""The control panel's server side: the gate cannot be talked round from the page."""
import json

import pytest
from fastapi.testclient import TestClient

from lma import approvals, console, gate, switches, whatif


@pytest.fixture
def client():
    client = TestClient(console.app)
    client.post("/api/reset", json={})
    return client


def replay(client):
    lines = [json.loads(line) for line in client.post("/api/replay", json={}).text.splitlines()]
    outcomes = [o for line in lines[:-1] for o in line["outcomes"]]
    return outcomes, lines[-1]["result"]


def test_replay_streams_every_order_and_names_the_rejected_ones(client):
    outcomes, result = replay(client)
    assert {o: outcomes.count(o) for o in set(outcomes)} == {"match": 597, "rejected": 3}
    assert [r["id"] for r in result["rejected"]] == ["ORD-00041", "ORD-00042", "ORD-00043"]
    assert result["groups"] == [] and result["compared"]["pricing"] == 597


def test_approval_alone_is_not_enough_with_a_wrong_rule(client):
    client.post("/api/approve", json={"module": "pricing", "by": "Demo reviewer"})
    client.post("/api/change", json={"change": "inclusive_tiers"})
    refused = client.post("/api/cutover", json={"module": "pricing"})   # the page never even replayed
    assert refused.status_code == 409 and "52 orders" in refused.json()["reasons"][0]
    assert switches.load_switches()["pricing"] == "legacy"


def test_clean_replay_alone_is_not_enough(client):
    replay(client)
    refused = client.post("/api/cutover", json={"module": "pricing"})
    assert refused.status_code == 409 and "not approved" in refused.json()["reasons"][0]


@pytest.mark.parametrize("change", ["accept_empty", "accept_zero_qty"])
def test_a_validation_mistake_locks_both_modules(client, change):
    client.post("/api/change", json={"change": change})
    state = replay(client)[1]["state"]
    assert [state["modules"][m]["mismatched"] for m in console.MODULES] == [1, 1]
    for module in console.MODULES:
        client.post("/api/approve", json={"module": module, "by": "Demo reviewer"})
        assert client.post("/api/cutover", json={"module": module}).status_code == 409


def test_cutover_drill_and_new_code_all_lead_back_to_legacy(client):
    client.post("/api/approve", json={"module": "pricing", "by": "Demo reviewer"})
    assert client.post("/api/drill", json={"module": "pricing"}).status_code == 409
    assert client.post("/api/cutover", json={"module": "pricing"}).json()["changed"]
    drill = client.post("/api/drill", json={"module": "pricing"}).json()
    assert drill["requests"] == drill["served_by_modern"] + drill["served_by_legacy"] == 1200
    assert drill["served_by_modern"] > 0 and drill["started_after_rollback"] > 0
    assert drill["wrong_or_failed"] == drill["started_after_rollback_served_by_modern"] == 0
    assert client.post("/api/cutover", json={"module": "pricing"}).json()["changed"]
    state = client.post("/api/change", json={"change": "stack_promo"}).json()   # new code is untested
    assert state["modules"]["pricing"]["route"] == "legacy"


@pytest.mark.parametrize("change", sorted(whatif.WRONG_RULES))
def test_every_wrong_rule_is_shown_with_its_rule_and_a_first_difference(client, change):
    client.post("/api/change", json={"change": change})
    groups = replay(client)[1]["groups"]
    assert groups[0]["rule"] == whatif.WRONG_RULES[change].rule
    assert all(any(not row["same"] for row in order["rows"]) for g in groups for order in g["orders"])


def test_bad_requests_are_refused(client):
    assert client.post("/api/approve", json={"module": "pricing", "by": "  "}).status_code == 422
    assert client.post("/api/approve", json={"module": "tax", "by": "x"}).status_code == 404
    assert client.post("/api/change", json={"change": "nope"}).status_code == 404
    assert client.get("/api/order/ORD-99999").status_code == 404
    assert client.get("/api/start", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/api/order/ORD-00041").json()["comparisons"] == []


def test_spec_edited_during_the_replay_is_noticed(client, tmp_path, monkeypatch):
    approvals.set_status("pricing", "approved", "Demo reviewer")
    real = gate.harness.replay

    def replay_while_the_spec_changes(*args):
        monkeypatch.setattr(approvals, "spec_hash", lambda module: "edited")
        return real(*args)

    monkeypatch.setattr(gate.harness, "replay", replay_while_the_spec_changes)
    assert "not approved" in gate.cut_over("pricing", "modern").reasons[0]
