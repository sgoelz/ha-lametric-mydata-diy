import sys

import pytest

if sys.platform == "darwin":

    @pytest.fixture
    def mock_bluetooth_adapters():
        """The HA test plugin patches a Linux-only Bluetooth helper."""
