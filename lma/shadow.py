"""Runs the new code next to the old one without the caller noticing.

The request hands over a copy of the order and of the legacy answer, then returns. One daemon
thread does the comparison. If it falls behind, new comparisons are dropped and counted: losing
evidence is acceptable, slowing a customer request is not.
"""
from __future__ import annotations

import copy
import json
import logging
import queue
import threading
import time
from collections import deque
from datetime import UTC, datetime
from pathlib import Path

from lma.adapters import Impl
from lma.harness import diff_fields

log = logging.getLogger("lma.shadow")


class ShadowRunner:
    def __init__(self, log_file: Path | None = None, max_waiting: int = 1000,
                 keep_differences: int = 1000) -> None:
        self.log_file = log_file
        self.differences: deque[dict] = deque(maxlen=keep_differences)
        self.compared = self.different = self.dropped = self.log_failures = 0
        self._waiting: queue.Queue = queue.Queue(maxsize=max_waiting)
        self._worker: threading.Thread | None = None
        self._start_lock = threading.Lock()

    def submit(self, module: str, modern: Impl, order: dict, legacy_result: dict) -> None:
        """Queue one comparison. Never waits for it and never raises."""
        try:
            self._waiting.put_nowait((module, modern, copy.deepcopy(order), copy.deepcopy(legacy_result)))
            self._start()
        except Exception as exc:
            self.dropped += 1
            if not isinstance(exc, queue.Full):
                log.exception("shadow comparison was not queued")

    def drain(self, timeout: float = 5.0) -> bool:
        """Wait until the queue is empty. For tests and tools, not for requests."""
        deadline = time.monotonic() + timeout
        while self._waiting.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.002)
        return self._waiting.unfinished_tasks == 0

    def summary(self) -> dict:
        return {"compared": self.compared, "different": self.different, "dropped": self.dropped,
                "waiting": self._waiting.unfinished_tasks, "log_failures": self.log_failures}

    def _start(self) -> None:
        with self._start_lock:
            if self._worker is None:
                self._worker = threading.Thread(target=self._run, name="lma-shadow", daemon=True)
                self._worker.start()

    def _run(self) -> None:
        while True:
            job = self._waiting.get()
            try:
                self._compare(*job)
            except Exception:
                log.exception("shadow comparison failed")
            finally:
                self._waiting.task_done()

    def _compare(self, module: str, modern: Impl, order: dict, legacy_result: dict) -> None:
        original = copy.deepcopy(order)
        try:
            modern_result = modern(order)
            fields = diff_fields(legacy_result, modern_result)
        except BaseException as exc:  # even SystemExit must not end the worker
            modern_result, fields = {"error": repr(exc)}, ["<exception>"]
        self.compared += 1
        if not fields:
            return
        self.different += 1
        entry = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "module": module,
                 "id": original.get("id"), "fields": fields, "input": original,
                 "legacy": legacy_result, "modern": modern_result}
        self.differences.append(entry)
        log.warning("shadow difference module=%s order=%s fields=%s", module, entry["id"], fields)
        if self.log_file is not None:
            try:
                with self.log_file.open("a") as handle:
                    handle.write(json.dumps(entry, sort_keys=True, default=repr) + "\n")
            except OSError as exc:
                self.log_failures += 1
                log.error("could not write the shadow log: %r", exc)
