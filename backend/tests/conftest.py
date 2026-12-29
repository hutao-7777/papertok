"""pytest configuration for backend tests."""

import pytest


pytest_plugins = []


def pytest_configure(config):
    """Set asyncio mode to auto for compatibility with async fixtures."""
    config.option.asyncio_mode = "auto"
    config.addinivalue_line(
        "markers",
        "real_default_db_path: opt out of the isolated default config DB path",
    )


@pytest.fixture(autouse=True)
def _isolate_default_config_db(request, monkeypatch, tmp_path):
    """Keep AgentConfig.load() away from the developer's real settings DB."""
    if request.node.get_closest_marker("real_default_db_path"):
        return
    monkeypatch.setattr(
        "app.config._default_db_path",
        lambda: str(tmp_path / "nonexistent" / "paperagent.db"),
    )
