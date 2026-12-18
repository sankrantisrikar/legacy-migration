import pytest

from lma import recorder


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    """Each test gets its own approval store and routing switches."""
    monkeypatch.setenv("LMA_STATE_DIR", str(tmp_path / "state"))


@pytest.fixture(scope="session")
def records():
    return recorder.load()
