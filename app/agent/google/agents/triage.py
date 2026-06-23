"""Triage sub-agent: classifies the user query and writes the route into state.

The triage agent runs first in the SequentialAgent pipeline. It calls
`classify_request` exactly once, which writes the chosen route (`dinner` or
`timeout`) into session state under `TRIAGE_ROUTE_STATE_KEY`. The responder
sub-agent later reads that key to pick which branch tool to call.
"""

from __future__ import annotations

from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.lite_llm import LiteLlm
from google.adk.tools.tool_context import ToolContext
from google.genai import types
from pyshipt_opsml.scouter import trace

from ...shared import get_agent_state
from .callbacks import (
    QUERY_STATE_KEY,
    TOOL_CALLS_STATE_KEY,
    TRIAGE_RESPONSE_STATE_KEY,
    TRIAGE_ROUTE_STATE_KEY,
    attach_agent_eval,
    capture_tool_call,
)

TRIAGE_AGENT_NAME = "triage_agent"


def classify_request(query: str, tool_context: ToolContext) -> dict[str, Any]:
    """Classify the query as the `dinner` or `timeout` route.

    Uses a deterministic keyword check (timeout-related phrasing routes to
    `timeout`, everything else to `dinner`) so the triage step stays
    reproducible across evaluation runs. Writes the chosen route into session
    state for the responder to read.

    Args:
        query: Natural language user query to classify.
        tool_context: ADK tool context; the route is written to its `state`.

    Returns:
        Dict with `status`, `query`, and `route` (`dinner` or `timeout`).
    """
    tracer = trace.get_tracer("evaluate.agent.google.tools")
    lowered = query.lower()
    route = "timeout" if "timeout" in lowered or "times out" in lowered else "dinner"
    tool_context.state[TRIAGE_ROUTE_STATE_KEY] = route
    with tracer.start_as_current_span("tool.classify_request") as span:
        span.set_attribute("tool.name", "classify_request")
        span.set_attribute("tool.query", query)
        span.set_attribute("tool.route", route)
        return {"status": "success", "query": query, "route": route}


def _after_triage_agent(callback_context: CallbackContext) -> types.Content | None:
    """Emit one Scouter eval record for the triage turn.

    Reads the captured tool call list, the resolved route, and the model's
    response text (`output_key=TRIAGE_RESPONSE_STATE_KEY` puts it in state),
    then calls `attach_agent_eval` to publish the record. When the model
    produced no text, synthesizes a short acknowledgement from the route so
    the eval context's `response` field is always populated.

    Args:
        callback_context: ADK after-agent callback context.

    Returns:
        Always `None` (no override of the agent's output).
    """
    agent_state = get_agent_state()
    state = callback_context.state
    tool_calls = list(state.get(TOOL_CALLS_STATE_KEY, []))
    names = [str(call.get("name", "")) for call in tool_calls]
    triage_route = str(state.get(TRIAGE_ROUTE_STATE_KEY, ""))
    response = str(state.get(TRIAGE_RESPONSE_STATE_KEY, ""))
    if not response and triage_route:
        response = f"The request is routed to {triage_route}."

    attach_agent_eval(
        callback_context,
        agent_name=TRIAGE_AGENT_NAME,
        profile_uid=agent_state.triage_eval_profile_uid,
        context={
            "query": str(state.get(QUERY_STATE_KEY, "")),
            "response": response,
            "tool_call_names": names,
            "tool_call_trajectory": " -> ".join(names),
            "tool_calls": tool_calls,
            "triage_route": triage_route,
        },
        span_name="triage.callback",
        tracer_name="evaluate.agent.google.triage",
    )
    return None


def build_triage_agent() -> LlmAgent:
    """Build the triage `LlmAgent` from the `triage_prompt` card.

    The agent is wired so that:

    * `output_key=TRIAGE_RESPONSE_STATE_KEY` captures the model's response
      text into session state, where the eval callback reads it.
    * `disallow_transfer_to_parent` / `disallow_transfer_to_peers` keep the
      sub-agent inside the SequentialAgent pipeline.
    * `after_tool_callback=capture_tool_call` records every tool invocation
      into session state for the eval payload.

    Returns:
        Configured `LlmAgent` with `classify_request` registered.
    """
    agent_state = get_agent_state()
    return LlmAgent(
        name=TRIAGE_AGENT_NAME,
        model=LiteLlm(model=agent_state.triage_model_name, **agent_state.model_kwargs),
        description="Classifies the user request into a route.",
        instruction=agent_state.triage_instruction,
        output_key=TRIAGE_RESPONSE_STATE_KEY,
        tools=[classify_request],
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
        after_tool_callback=capture_tool_call,
        after_agent_callback=_after_triage_agent,
    )
