"""Shared pytest setup.

Tests marked ``@pytest.mark.hardware`` need the real audio interface (and sometimes the
Minitel). They are skipped unless pytest is run with a marker expression that names them:

    pytest -m hardware
"""

import pytest


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if "hardware" in (config.option.markexpr or ""):
        return
    skip = pytest.mark.skip(reason="needs audio hardware; run with: pytest -m hardware")
    for item in items:
        if "hardware" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def private_settings(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    """Every test gets its own settings file (settings.py), never the user's real one. Child
    processes (``mts designer`` in the browser tests) inherit it through the environment."""
    path = tmp_path_factory.mktemp("settings") / "settings.json"
    monkeypatch.setenv("MTS_SETTINGS", str(path))
    return path
