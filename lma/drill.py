"""Rollback drill: send recorded orders from several threads and roll back in the middle.

The traffic is simulated. The router, the switch file, the rollback and both code paths are the real ones.
"""
from __future__ import annotations

import itertools
import threading
import time

from lma import switches
from lma.router import Router


def rollback_during_traffic(router: Router, module: str, records: list[dict], requests: int = 1200,
                            threads: int = 4) -> dict:
    usable = [r for r in records if r["output"][module] is not None]
    tickets, seen, halfway = itertools.count(), [], threading.Event()

    def worker() -> None:
        while (ticket := next(tickets)) < requests:
            if ticket == requests // 2:
                halfway.set()
            record = usable[ticket % len(usable)]
            started = time.monotonic()
            try:
                result, served_by = router.answer(module, record["input"])
                correct = result == record["output"][module]
            except Exception:
                served_by, correct = "error", False
            seen.append((started, time.monotonic(), served_by, correct))

    workers = [threading.Thread(target=worker) for _ in range(threads)]
    for thread in workers:
        thread.start()
    halfway.wait(10)
    rollback_began = time.monotonic()
    switches.rollback(module)
    rollback_done = time.monotonic()
    for thread in workers:
        thread.join()
    after = [served_by for started, _, served_by, _ in seen if started > rollback_done]
    return {"module": module, "requests": len(seen), "threads": threads,
            "served_by_modern": sum(s == "modern" for *_, s, _ in seen),
            "served_by_legacy": sum(s == "legacy" for *_, s, _ in seen),
            "wrong_or_failed": sum(not correct for *_, correct in seen),
            "in_flight_during_rollback": sum(start < rollback_done and end > rollback_began
                                             for start, end, *_ in seen),
            "started_after_rollback": len(after),
            "started_after_rollback_served_by_modern": after.count("modern"),
            "rollback_ms": round((rollback_done - rollback_began) * 1000, 2)}
