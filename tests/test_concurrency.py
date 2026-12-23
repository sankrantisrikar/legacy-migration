"""Many requests at once: the legacy globals, the switch file and a rollback during traffic."""
import json
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
import uvicorn

from legacy import ordmgr
from lma import adapters, api, gate, switches
from lma.approvals import set_status
from lma.router import Router

FREE = {"id": "BIG", "region": "SR", "ship": "STD", "lines": [
    {"sku": "A100", "qty": 20, "price": 10.0, "weight": 1.0}]}
PAID = {"id": "SMALL", "region": "SR", "ship": "STD", "lines": [
    {"sku": "A100", "qty": 1, "price": 10.0, "weight": 1.0}]}


def test_two_orders_never_mix_inside_the_legacy_globals(monkeypatch):
    """Pause one order between pricing and shipping, where the hidden global is set but not read."""
    real_ship_cost = ordmgr.ship_cost
    paused, resume = threading.Event(), threading.Event()

    def slow_ship_cost(order):
        if order["id"] == "SMALL":
            paused.set()
            resume.wait(0.3)
        return real_ship_cost(order)

    monkeypatch.setattr(ordmgr, "ship_cost", slow_ship_cost)
    with ThreadPoolExecutor(2) as pool:
        small = pool.submit(adapters.legacy_shipping, PAID)
        assert paused.wait(2)
        big = pool.submit(adapters.legacy_pricing, FREE)   # without the lock this sets gross to 200
        time.sleep(0.05)
        resume.set()
        assert small.result()["cost"] == 7.0               # not 0.0, the free shipping of the other order
        assert big.result()["gross"] == 200.0


def test_legacy_answers_stay_correct_under_eight_threads(records):
    usable = [r for r in records if r["output"]["pricing"]]
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)   # makes a race frequent instead of rare
    try:
        with ThreadPoolExecutor(8) as pool:
            for module in ("pricing", "shipping"):
                answers = list(pool.map(adapters.LEGACY[module], [r["input"] for r in usable] * 4))
                assert answers == [r["output"][module] for r in usable] * 4
    finally:
        sys.setswitchinterval(interval)


def test_reader_never_sees_half_a_switch_file():
    done = threading.Event()

    def keep_switching():
        while not done.is_set():
            switches.set_switch("pricing", "modern")
            switches.rollback("pricing")

    switches.set_switch("shipping", "shadow")
    writer = threading.Thread(target=keep_switching)
    writer.start()
    try:
        for _ in range(3000):
            seen = switches.load_switches()
            assert seen["shipping"] == "shadow" and seen.get("pricing") in (None, "legacy", "modern")
    finally:
        done.set()
        writer.join()


def test_changes_to_different_modules_are_not_lost():
    def switch_many(module):
        for _ in range(50):
            switches.rollback(module)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(switch_many, ["pricing", "shipping", "tax"]))
    assert switches.load_switches() == {"pricing": "legacy", "shipping": "legacy", "tax": "legacy"}


@pytest.mark.parametrize("damage", ["", "{", "[]", '"text"', '{"pricing": "modern"}',
                                    '{"pricing": {"mode": "bogus", "change": "1"}}'])
def test_damaged_switch_file_means_legacy_and_rollback_still_works(damage):
    switches.set_switch("pricing", "modern")
    switches.switches_path().write_text(damage)
    assert Router().mode("pricing") == "legacy"
    switches.rollback("pricing")
    assert json.loads(switches.switches_path().read_text())["pricing"]["mode"] == "legacy"


def test_rollback_works_while_another_process_holds_the_writer_lock(monkeypatch):
    monkeypatch.setattr(switches, "LOCK_WAIT_SECONDS", 0.2)
    switches.set_switch("pricing", "modern")
    code = ("import fcntl, sys, time; f = open(sys.argv[1], 'w'); fcntl.flock(f, fcntl.LOCK_EX);"
            "print('held', flush=True); time.sleep(30)")
    holder = subprocess.Popen([sys.executable, "-c", code, str(switches.state_dir() / "routing.lock")],
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        assert not switches.set_if_unchanged("pricing", "modern", switches.change_id("pricing"))
        switches.rollback("pricing")
        assert switches.load_switches() == {"pricing": "legacy"}
    finally:
        holder.kill()
        holder.communicate()


def test_a_slow_cutover_cannot_undo_a_rollback(monkeypatch):
    set_status("pricing", "approved", "test-reviewer")
    real_replay = gate.harness.replay

    def replay_with_a_rollback_in_the_middle(*args):
        switches.rollback("pricing")
        return real_replay(*args)

    monkeypatch.setattr(gate.harness, "replay", replay_with_a_rollback_in_the_middle)
    decision = gate.cut_over("pricing", "modern")
    assert not decision.changed and "changed while the checks were running" in decision.reasons[0]
    assert switches.load_switches() == {"pricing": "legacy"}


@pytest.fixture
def server(monkeypatch):
    """The real API on a real socket. Old and new code answer with different, recognisable values."""
    entered, release = threading.Event(), threading.Event()
    release.set()

    def marked(code):
        def answer(order):
            first = code
            if code == "modern":
                entered.set()
                release.wait(5)
            time.sleep(0.001)   # room for the switch to change in the middle of a request
            return {"first": first, "second": code, "id": order["id"]}
        return answer

    monkeypatch.setattr(api.router, "legacy", {"pricing": marked("legacy")})
    monkeypatch.setattr(api.router, "modern", {"pricing": marked("modern")})
    live = uvicorn.Server(uvicorn.Config(api.app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=live.run)
    thread.start()
    while not live.started:
        time.sleep(0.01)
    port = live.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}", entered, release
    release.set()
    live.should_exit = True
    thread.join(10)


def test_a_request_in_flight_keeps_its_answer_and_the_next_one_uses_legacy(server):
    link, entered, release = server
    switches.set_switch("pricing", "modern")
    release.clear()
    with ThreadPoolExecutor(1) as pool, httpx.Client(base_url=link, timeout=10) as client:
        waiting = pool.submit(httpx.post, f"{link}/route/pricing", json=PAID, timeout=10)
        assert entered.wait(5)              # the new code is running this request
        switches.rollback("pricing")        # returns although a request is in flight
        after = client.post("/route/pricing", json=FREE).json()
        assert not waiting.done()
        release.set()
        before = waiting.result().json()
    assert (before["served_by"], before["result"]["first"], before["result"]["second"]) == ("modern",) * 3
    assert (after["served_by"], after["result"]["first"], after["result"]["second"]) == ("legacy",) * 3


def test_every_request_gets_one_consistent_answer_while_the_switch_flips(server):
    link, _, _ = server
    answers, lock, stop = [], threading.Lock(), threading.Event()

    def send(worker):
        with httpx.Client(base_url=link, timeout=10) as client:
            number = 0
            while not stop.is_set():
                order = {**PAID, "id": f"{worker}-{number}"}
                started = time.monotonic()
                reply = client.post("/route/pricing", json=order)
                with lock:
                    answers.append((order["id"], started, reply.status_code, reply.json()))
                number += 1

    workers = [threading.Thread(target=send, args=(n,)) for n in range(6)]
    for worker in workers:
        worker.start()
    for _ in range(40):
        switches.set_switch("pricing", "modern")
        time.sleep(0.01)
        switches.rollback("pricing")
        time.sleep(0.01)
    rolled_back = time.monotonic()
    time.sleep(0.2)
    stop.set()
    for worker in workers:
        worker.join()

    assert {status for _, _, status, _ in answers} == {200}
    assert {body["served_by"] for *_, body in answers} == {"legacy", "modern"}
    for order_id, started, _, body in answers:
        result = body["result"]
        assert result == {"first": body["served_by"], "second": body["served_by"], "id": order_id}
        if started > rolled_back:
            assert body["served_by"] == "legacy"
    assert sum(started > rolled_back for _, started, _, _ in answers) > 0
