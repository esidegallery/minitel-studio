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
