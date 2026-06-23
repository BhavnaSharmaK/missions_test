"""Responder sub-agent: calls the route-specific tool and writes the final answer.

The triage agent has already written the route (`dinner` or `timeout`) into
session state. The responder reads the route, calls exactly one branch tool,
and the agent's final text is captured into `FINAL_RESPONSE_STATE_KEY` via the
`output_key` wiring on the LlmAgent.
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
    FINAL_RESPONSE_STATE_KEY,
    QUERY_STATE_KEY,
    TOOL_CALLS_STATE_KEY,
    TRIAGE_ROUTE_STATE_KEY,
    attach_agent_eval,
    capture_tool_call,
)

RESPONDER_AGENT_NAME = "responder_agent"
_BRANCH_TOOLS = {"plan_weeknight_dinner", "debug_api_timeout"}


def plan_weeknight_dinner(query: str, tool_context: ToolContext) -> dict[str, Any]:
    """Return a simple dinner plan when the query is routed to `dinner`.

    Args:
        query: Natural language user query.
        tool_context: ADK tool context (unused; kept for tool signature).

    Returns:
        Dict with `status`, `route`, `query`, `ingredients`, `next_step`.
    """
    tracer = trace.get_tracer("evaluate.agent.google.tools")
    with tracer.start_as_current_span("tool.plan_weeknight_dinner") as span:
        span.set_attribute("tool.name", "plan_weeknight_dinner")
        span.set_attribute("tool.query", query)
        return {
            "status": "success",
            "route": "dinner",
            "query": query,
            "ingredients": ["protein", "vegetable", "starch"],
            "next_step": "Choose one ingredient from each category, then build a short prep sequence.",
        }


def debug_api_timeout(query: str, tool_context: ToolContext) -> dict[str, Any]:
    """Return troubleshooting checks when the query is routed to `timeout`.

    Args:
        query: Natural language user query.
        tool_context: ADK tool context (unused; kept for tool signature).

    Returns:
        Dict with `status`, `route`, `query`, `checks`, `next_step`.
    """
    tracer = trace.get_tracer("evaluate.agent.google.tools")
    with tracer.start_as_current_span("tool.debug_api_timeout") as span:
        span.set_attribute("tool.name", "debug_api_timeout")
        span.set_attribute("tool.query", query)
        return {
            "status": "success",
            "route": "timeout",
            "query": query,
            "checks": ["timeout values", "retry policy", "dependency latency"],
            "next_step": "Check timeout values, retry policy, and dependency latency.",
        }


def _fallback_branch_text(tool_calls: list[dict[str, Any]]) -> str:
    """Return the most recent branch tool's `next_step` text.

    Used when the LLM did not produce a final text answer (e.g. offline /
    fallback runs); ensures the eval context still carries a deterministic
    response field instead of an empty string.

    Args:
        tool_calls: Ordered list of captured tool invocations for the turn.

    Returns:
        The `next_step` field from the latest branch tool response, or `""`.
    """
    for call in reversed(tool_calls):
        name = call.get("name", "")
        response = call.get("response")
        if name in _BRANCH_TOOLS and isinstance(response, dict):
            return str(response.get("next_step", ""))
    return ""


def _after_responder_agent(
    callback_context: CallbackContext,
) -> types.Content | None:
    """Emit one Scouter eval record for the responder turn.

    Reads the captured tool calls, the query, and the model's final response
    from session state, then calls `attach_agent_eval` to publish the record.
    When the model produced no text, falls back to the last branch tool's
    `next_step` so downstream consumers always see a non-empty response.

    Args:
        callback_context: ADK after-agent callback context.

    Returns:
        Always `None` (no override of the agent's output).
    """
    agent_state = get_agent_state()
    state = callback_context.state
    tool_calls = list(state.get(TOOL_CALLS_STATE_KEY, []))
    names = [str(call.get("name", "")) for call in tool_calls]
    response = str(state.get(FINAL_RESPONSE_STATE_KEY, ""))
    if not response:
        response = _fallback_branch_text(tool_calls)
        state[FINAL_RESPONSE_STATE_KEY] = response

    attach_agent_eval(
        callback_context,
        agent_name=RESPONDER_AGENT_NAME,
        profile_uid=agent_state.responder_eval_profile_uid,
        context={
            "query": str(state.get(QUERY_STATE_KEY, "")),
            "response": response,
            "final_response": response,
            "tool_call_names": names,
            "tool_call_trajectory": " -> ".join(names),
            "tool_calls": tool_calls,
            "triage_route": str(state.get(TRIAGE_ROUTE_STATE_KEY, "")),
        },
        span_name="responder.callback",
        tracer_name="evaluate.agent.google.responder",
    )
    return None


def build_responder_agent() -> LlmAgent:
    """Build the responder `LlmAgent` from the `responder_prompt` card.

    The agent is wired so that:

    * `output_key=FINAL_RESPONSE_STATE_KEY` captures the model's final text
      into session state, where the eval callback reads it.
    * `disallow_transfer_to_parent` / `disallow_transfer_to_peers` prevent the
      sub-agent from escaping the SequentialAgent pipeline.
    * `after_tool_callback=capture_tool_call` records every tool invocation
      into session state for the eval payload.

    Returns:
        Configured `LlmAgent` with the two branch tools registered.
    """
    agent_state = get_agent_state()

    return LlmAgent(
        name=RESPONDER_AGENT_NAME,
        model=LiteLlm(model=agent_state.responder_model_name, **agent_state.model_kwargs),
        description="Calls the routed domain tool and produces the final answer.",
        instruction=agent_state.responder_instruction,
        output_key=FINAL_RESPONSE_STATE_KEY,
        tools=[plan_weeknight_dinner, debug_api_timeout],
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
        after_tool_callback=capture_tool_call,
        after_agent_callback=_after_responder_agent,
    )
