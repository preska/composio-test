"""Fixtures shared by unit and integration tests."""

import pytest
from support import make_world


@pytest.fixture
def env():
    """(settings, store, roster, gateway) in dry run."""
    return make_world()


@pytest.fixture
def setup():
    """Same as env; the agent tests use this name."""
    return make_world()
