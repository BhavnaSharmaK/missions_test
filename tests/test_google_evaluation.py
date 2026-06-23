import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from google.genai import types

from app.agent.google.evaluation.evaluate import GoogleEvalOrchestrator
from app.agent.google.evaluation.user_agent import SimulatedUserAgent


class _FakeSessionService:
    """In-process session service stub."""

    def __init__(self) -> None:
        self._counter = 0

    async def create_session(self, **_: Any) -> SimpleNamespace:
        self._counter += 1
        return SimpleNamespace(id=f"session-{self._counter}")


class _FakeRunner:
    """ADK runner stub that yields one final-response event."""

    def __init__(self, text: str = "fake answer") -> None:
        self.text = text

    async def run_async(self, **_: Any) -> Any:
        content = types.Content(parts=[types.Part(text=self.text)])
        event = SimpleNamespace(is_final_response=lambda: True, content=content)
        yield event


def test_eval_orchestrator_init_and_run_sync() -> None:
    """GoogleEvalOrchestrator() constructs successfully and _run_sync works."""
    orchestrator = GoogleEvalOrchestrator()
    try:

        async def _coro() -> str:
            return "run_sync_result"

        result = orchestrator._run_sync(_coro())
        assert result == "run_sync_result"
    finally:
        orchestrator.close()


def test_evaluate_main_prints_results(monkeypatch: Any, capsys: pytest.CaptureFixture[str]) -> None:
    """evaluate.main() runs through the full print/teardown path."""
    from app.agent.google.evaluation import evaluate

    mock_detail = SimpleNamespace(
        traces_as_table=lambda: None,
        tasks_as_table=lambda: None,
        agent_results_as_table=lambda **_: None,
    )
    mock_results = SimpleNamespace(
        metrics=SimpleNamespace(
            total_scenarios=2,
            passed_scenarios=2,
            overall_pass_rate=1.0,
        ),
        as_table=lambda **_: None,
        agent_summary_table=lambda: None,
        get_scenario_detail=lambda _id: mock_detail,
    )
    mock_orchestrator = SimpleNamespace(
        run=lambda: mock_results,
        close=lambda: None,
    )

    monkeypatch.setattr(evaluate, "GoogleEvalOrchestrator", lambda: mock_orchestrator)
    monkeypatch.setattr(evaluate, "teardown", lambda: None)

    evaluate.main()

    out = capsys.readouterr().out
    assert "Scenarios" in out


def test_simulated_user_turn_async_returns_text() -> None:
    """_turn_async creates a session, iterates the runner, and returns text."""
    sim = SimulatedUserAgent.__new__(SimulatedUserAgent)
    sim._session_service = _FakeSessionService()
    sim._runner = _FakeRunner("sim response text")
    sim._sessions = {}

    result = asyncio.run(sim._turn_async("s1", "agent response"))
    assert result == "sim response text"


def test_simulated_user_turn_async_hits_session_cache() -> None:
    """Calling _turn_async twice for the same scenario reuses the session."""
    sim = SimulatedUserAgent.__new__(SimulatedUserAgent)
    svc = _FakeSessionService()
    sim._session_service = svc
    sim._runner = _FakeRunner("cached")
    sim._sessions = {}

    asyncio.run(sim._turn_async("s1", "first call"))
    creation_count_after_first = svc._counter

    asyncio.run(sim._turn_async("s1", "second call"))
    # No new session should have been created
    assert svc._counter == creation_count_after_first


def test_simulated_user_turn_async_exception_returns_done() -> None:
    """_turn_async returns 'DONE' when the runner raises an exception."""
    sim = SimulatedUserAgent.__new__(SimulatedUserAgent)
    sim._session_service = _FakeSessionService()
    sim._sessions = {}

    class _BrokenRunner:
        async def run_async(self, **_: Any) -> Any:
            raise RuntimeError("broken runner")
            yield  # pragma: no cover – makes this an async generator

    sim._runner = _BrokenRunner()
    result = asyncio.run(sim._turn_async("s2", "agent response"))
    assert result == "DONE"


def test_simulated_user_close_without_owned_runner() -> None:
    """close() is a no-op when _owned_async_runner is None."""
    sim = SimulatedUserAgent.__new__(SimulatedUserAgent)
    sim._owned_async_runner = None
    sim.close()  # must not raise


def test_simulated_user_turn_factory_calls_run_sync() -> None:
    """turn_factory returns a callable that drives _turn_async via _run_sync."""
    sim = SimulatedUserAgent.__new__(SimulatedUserAgent)
    sim._session_service = _FakeSessionService()
    sim._runner = _FakeRunner("factory answer")
    sim._sessions = {}

    # Use the real asyncio.Runner as the sync bridge (mirrors production code)
    owned_runner = asyncio.Runner()
    sim._owned_async_runner = owned_runner
    sim._run_sync = owned_runner.run

    turn_fn = sim.turn_factory("scenario-x")
    result = turn_fn("initial query", "agent says hello", [])
    assert result == "factory answer"

    owned_runner.close()
