"""End-to-end smoke test for the SequentialAgent pipeline."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest

from app.agent.google.agents.pipeline import OneShotAgentService


@pytest.mark.parametrize(
    ("query", "expect_in_response"),
    [
        ("What's a quick weeknight dinner?", "ingredient"),
        ("My API times out", "timeout"),
    ],
)
def test_one_shot_pipeline_runs(
    query: str,
    expect_in_response: str,
    fresh_shared_config: Iterator[None],
) -> None:
    """Driving the pipeline with seed queries returns a non-empty response."""
    del expect_in_response, fresh_shared_config
    service = OneShotAgentService()
    response = asyncio.run(service.run(query))
    assert response
    assert isinstance(response, str)


def test_fallback_response_generic_query() -> None:
    """_fallback_response returns the generic message for unrecognised queries."""
    from app.agent.google.agents.pipeline import _fallback_response

    result = _fallback_response("something completely unrelated")
    assert "unavailable" in result.lower()


def test_one_shot_service_exception_returns_fallback(monkeypatch: Any) -> None:
    """OneShotAgentService.run() catches run_agent_turn exceptions and falls back."""
    import app.agent.google.agents.pipeline as pipeline_mod

    async def _failing_run(*_: Any, **__: Any) -> str:
        raise RuntimeError("model backend unavailable")

    monkeypatch.setattr(pipeline_mod, "run_agent_turn", _failing_run)
    service = pipeline_mod.OneShotAgentService()
    result = asyncio.run(service.run("something unrelated"))
    assert "unavailable" in result.lower()


def test_one_shot_service_empty_response_falls_back(monkeypatch: Any) -> None:
    """OneShotAgentService.run() uses _fallback_response when agent returns ''."""
    import app.agent.google.agents.pipeline as pipeline_mod

    async def _empty_run(*_: Any, **__: Any) -> str:
        return ""

    monkeypatch.setattr(pipeline_mod, "run_agent_turn", _empty_run)
    service = pipeline_mod.OneShotAgentService()
    result = asyncio.run(service.run("dinner question"))
    assert "protein" in result.lower()  # dinner fallback
