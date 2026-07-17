"""pytest configuration for backend tests."""

import pytest


pytest_plugins = []


def pytest_configure(config):
    """Set asyncio mode to auto for compatibility with async fixtures."""
    config.option.asyncio_mode = "auto"
