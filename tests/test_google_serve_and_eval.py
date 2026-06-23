"""Focused tests for serve and evaluation surfaces."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, cast

from google.genai import types

from app.agent.google.evaluation.evaluate import GoogleEvalOrchestrator
from app.agent.google.evaluation.user_agent import SimulatedUserAgent


class _FakeSessionService:
    async def create_session(self, **_: Any) -> SimpleNamespace:
        return SimpleNamespace(id="session-id")


class _FakeRunner:
    def __init__(self, text: str = "answer") -> None:
        self.text = text

    async def run_async(self, **_: Any) -> Any:
        content = types.Content(parts=[types.Part(text=self.text)])
        event = SimpleNamespace(is_final_response=lambda: True, content=content)
        yield event


def test_fastapi_health_and_ask() -> None:
    from app.agent.google.serve import fastapi_app

    state = SimpleNamespace(
        agent_state=fastapi_app.get_agent_state(),
        runner=_FakeRunner("api answer"),
        session_service=_FakeSessionService(),
    )
    request = cast(Any, SimpleNamespace(app=SimpleNamespace(state=state)))

    assert asyncio.run(fastapi_app.health(request))["status"] == "healthy"
    response = asyncio.run(fastapi_app.chat(request, fastapi_app.AgentRequest(query="My API times out")))
    assert response.response == "api answer"


def test_a2a_card_and_health() -> None:
    from app.agent.google.serve import a2a_app

    card = a2a_app._build_agent_card()
    assert card.name == "Interactive Support Agent"
    assert card.skills

    state = SimpleNamespace(agent_state=a2a_app.get_agent_state())
    request = cast(Any, SimpleNamespace(app=SimpleNamespace(state=state)))
    response = asyncio.run(a2a_app.health(request))
    assert response.status_code == 200


def test_eval_orchestrator_execute_and_close() -> None:
    orchestrator = GoogleEvalOrchestrator.__new__(GoogleEvalOrchestrator)
    orchestrator._sim_user = SimpleNamespace(
        turn_factory=lambda scenario_id: lambda *_: scenario_id,
        close=lambda: None,
    )

    def run(coro: Any, context: Any = None) -> str:
        del context
        coro.close()
        return "agent result"

    orchestrator._runner = SimpleNamespace(run=run, close=lambda: None)

    scenario = SimpleNamespace(id="scenario-1")
    assert orchestrator.execute_agent_turn(scenario, "message") == "agent result"
    assert orchestrator.simulated_user_fn("", "", []) == "scenario-1"
    orchestrator.close()


def test_eval_run_one_and_simulated_user_turn() -> None:
    orchestrator = GoogleEvalOrchestrator.__new__(GoogleEvalOrchestrator)
    orchestrator._session_service = _FakeSessionService()
    orchestrator._adk_runner = _FakeRunner("eval answer")

    assert asyncio.run(orchestrator._run_one("query")) == "eval answer"

    sim = SimulatedUserAgent.__new__(SimulatedUserAgent)
    sim._session_service = _FakeSessionService()
    sim._runner = _FakeRunner("DONE")
    sim._owned_async_runner = SimpleNamespace(close=lambda: None)
    sim._run_sync = lambda coro: (coro.close(), "DONE")[1]
    sim._sessions = {}
    turn = sim.turn_factory("scenario-2")
    assert turn("initial", "agent", []) == "DONE"
    sim.close()
