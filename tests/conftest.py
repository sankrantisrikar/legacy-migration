import os
import tempfile

import pytest

# Set before lma.api is imported: it opens its shadow log at import time.
os.environ["LMA_STATE_DIR"] = tempfile.mkdtemp(prefix="lma-test-")
from lma import recorder  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    """Each test gets its own approval store and routing switches."""
    monkeypatch.setenv("LMA_STATE_DIR", str(tmp_path / "state"))


@pytest.fixture(scope="session")
def records():
    return recorder.load()
