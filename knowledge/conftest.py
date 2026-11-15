# Lets pytest import the knowledge/ packages (search, sessions) from any working directory.
import pytest


@pytest.fixture(autouse=True)
def _no_session_store(tmp_path, monkeypatch):
    """Tests never read the developer's own session store (~/.autodocs/sessions): with none, defaults are the mocks."""
    monkeypatch.setenv("AUTODOCS_SESSIONS", str(tmp_path / "no-session-store"))
