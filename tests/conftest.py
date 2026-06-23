"""Shared pytest fixtures for the agent test suite."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from pyshipt_opsml.scouter.transport import MockConfig

from app.agent.shared import get_agent_state, teardown


@pytest.fixture(scope="session", autouse=True)
def _shared_config_session() -> Iterator[None]:
    """Initialize SharedConfig once per test session against MockConfig.

    Yields:
        Control to the test session.
    """
    get_agent_state(transport_config=MockConfig())
    yield
    teardown()


@pytest.fixture
def fresh_shared_config() -> Iterator[None]:
    """Reset the SharedConfig singleton around an individual test.

    Yields:
        Control to the test.
    """
    teardown()
    get_agent_state(transport_config=MockConfig())
    yield
    teardown()
    get_agent_state(transport_config=MockConfig())
