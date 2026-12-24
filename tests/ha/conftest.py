"""Fixtures for file feed tests."""

import pytest


@pytest.fixture
def mock_bluetooth_adapters():
    """Skip the plugin's unrelated patch of the removed habluetooth recover_adapter."""
