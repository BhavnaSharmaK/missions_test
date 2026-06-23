"""Focused tests for tools and ADK callback helpers."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Self, cast

from app.agent.google.agents import responder, triage
from app.agent.google.agents.callbacks import (
    FINAL_RESPONSE_STATE_KEY,
    QUERY_STATE_KEY,
    TOOL_CALLS_STATE_KEY,
    TRIAGE_ROUTE_STATE_KEY,
    attach_agent_eval,
    capture_tool_call,
    session_id,
)


def test_tools_return_expected_routes() -> None:
    timeout_context = cast(Any, SimpleNamespace(state={}))
    dinner_context = cast(Any, SimpleNamespace(state={}))
    responder_context = cast(Any, SimpleNamespace(state={}))

    assert triage.classify_request("My API times out", timeout_context)["route"] == "timeout"
    assert timeout_context.state[TRIAGE_ROUTE_STATE_KEY] == "timeout"
    assert triage.classify_request("Dinner idea", dinner_context)["route"] == "dinner"
    assert dinner_context.state[TRIAGE_ROUTE_STATE_KEY] == "dinner"
    assert responder.plan_weeknight_dinner("dinner", responder_context)["ingredients"] == [
        "protein",
        "vegetable",
        "starch",
    ]
    assert responder.debug_api_timeout("timeout", responder_context)["checks"] == [
        "timeout values",
        "retry policy",
        "dependency latency",
    ]


def test_capture_tool_call_and_derive_results() -> None:
    context = cast(Any, SimpleNamespace(state={}))
    tool = cast(Any, SimpleNamespace(name="classify_request"))
    response = {"status": "success", "route": "dinner"}

    capture_tool_call(tool, {"query": "Dinner"}, context, response)

    assert context.state[TOOL_CALLS_STATE_KEY] == [
        {"name": "classify_request", "arguments": {"query": "Dinner"}, "response": response}
    ]


def test_session_id_reads_callback_session() -> None:
    session = SimpleNamespace(id="session-123")
    context = cast(Any, SimpleNamespace(session=session))

    assert session_id(context) == "session-123"


def test_after_agent_callbacks_update_state(monkeypatch: Any) -> None:
    attached: list[dict[str, Any]] = []

    def record_eval(callback_context: Any, **kwargs: Any) -> None:
        attached.append(kwargs)

    monkeypatch.setattr(triage, "attach_agent_eval", record_eval)
    monkeypatch.setattr(responder, "attach_agent_eval", record_eval)
    state = {
        QUERY_STATE_KEY: "Dinner",
        TRIAGE_ROUTE_STATE_KEY: "dinner",
        TOOL_CALLS_STATE_KEY: [
            {"name": "classify_request", "arguments": {}, "response": {"route": "dinner"}},
            {
                "name": "plan_weeknight_dinner",
                "arguments": {},
                "response": {"route": "dinner", "next_step": "Pick ingredients."},
            },
        ],
    }
    context = cast(
        Any,
        SimpleNamespace(state=state, session=SimpleNamespace(id="session-123")),
    )

    assert triage._after_triage_agent(context) is None
    assert attached[0]["agent_name"] == triage.TRIAGE_AGENT_NAME
    assert attached[0]["context"]["triage_route"] == "dinner"

    assert responder._after_responder_agent(context) is None
    assert state[FINAL_RESPONSE_STATE_KEY] == "Pick ingredients."
    assert attached[1]["agent_name"] == responder.RESPONDER_AGENT_NAME
    assert attached[1]["context"]["final_response"] == "Pick ingredients."


def test_attach_agent_eval_uses_session_id(monkeypatch: Any) -> None:
    attached: dict[str, Any] = {}

    class FakeSpan:
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def attach_eval(self, **kwargs: Any) -> None:
            attached.update(kwargs)

    tracer = SimpleNamespace(start_as_current_span=lambda span_name: FakeSpan())
    monkeypatch.setattr("app.agent.google.agents.callbacks.trace.get_tracer", lambda tracer_name: tracer)
    context = cast(Any, SimpleNamespace(session=SimpleNamespace(id="session-123")))

    attach_agent_eval(
        context,
        agent_name="triage_agent",
        profile_uid="profile-123",
        context={"query": "Dinner"},
        span_name="triage.callback",
        tracer_name="evaluate.agent.google.triage",
    )

    assert attached["session_id"] == "session-123"
    assert attached["profile_uid"] == "profile-123"
