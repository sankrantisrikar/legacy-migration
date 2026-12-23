"""Starts the real control panel on a free port and stops it again. Shared by the tests and the recorder."""
from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@contextmanager
def running_console() -> Iterator[str]:
    process = subprocess.Popen([sys.executable, "-m", "lma", "console", "--no-browser"], cwd=ROOT,
                               stdout=subprocess.PIPE, text=True)
    try:
        link = re.search(r"http://\S+", process.stdout.readline())
        if link is None:
            raise RuntimeError("the control panel did not start")
        yield link.group()
    finally:
        process.terminate()
        process.communicate(timeout=10)
