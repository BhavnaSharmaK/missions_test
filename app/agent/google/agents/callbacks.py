"""Shared state keys, tool-capture callback, and the eval-attach helper.

Every sub-agent in the pipeline uses the same wiring:

* `capture_tool_call` runs as `after_tool_callback` and appends each tool
  invocation to session state under `TOOL_CALLS_STATE_KEY` so the eval
  callback can include the full trajectory in its context.
* `attach_agent_eval` runs from each `_after_*_agent` callback and emits one
  Scouter eval record via `span.attach_eval(...)`. The span is created as a
  child of the active request span so eval records share a trace id with the
  tool spans they describe.

Session state key conventions:

* `temp:query`           — set by the runner per request.
* `temp:tool_calls`      — appended to by every sub-agent's after_tool_callback.
* `temp:triage_route`    — written by `classify_request`.
* `temp:triage_response` — the triage agent's `output_key`.
* `temp:final_response`  — the responder agent's `output_key`.
"""

from __future__ import annotations

from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from pyshipt_opsml.scouter import trace

QUERY_STATE_KEY = "temp:query"
TOOL_CALLS_STATE_KEY = "temp:tool_calls"
TRIAGE_ROUTE_STATE_KEY = "temp:triage_route"
TRIAGE_RESPONSE_STATE_KEY = "temp:triage_response"
FINAL_RESPONSE_STATE_KEY = "temp:final_response"


def capture_tool_call(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
    tool_response: dict[str, Any],
) -> None:
    """Append one tool invocation to the session tool-call list.

    Wired in as `after_tool_callback` on every sub-agent. The captured entries
    are read later by `_after_*_agent` callbacks to build the eval context
    fields (`tool_call_names`, `tool_call_trajectory`, `tool_calls`).

    Args:
        tool: The tool that was invoked.
        args: Arguments passed to the tool by the model.
        tool_context: ADK tool context exposing session state.
        tool_response: Tool's return value.

    Returns:
        Always `None` (the captured response is not modified).
    """
    tool_calls = list(tool_context.state.get(TOOL_CALLS_STATE_KEY, []))
    tool_calls.append({"name": tool.name, "arguments": args, "response": tool_response})
    tool_context.state[TOOL_CALLS_STATE_KEY] = tool_calls


def session_id(callback_context: CallbackContext) -> str:
    """Return the ADK session id, or empty string when unavailable.

    Args:
        callback_context: ADK callback context.

    Returns:
        Session id string, or `""` when no session is attached.
    """
    session = getattr(callback_context, "session", None)
    return str(getattr(session, "id", "")) if session is not None else ""


def attach_agent_eval(
    callback_context: CallbackContext,
    *,
    agent_name: str,
    profile_uid: str,
    context: dict[str, Any],
    span_name: str,
    tracer_name: str,
) -> None:
    """Emit one Scouter eval record for a sub-agent's turn.

    Opens a child span under the active request span and calls
    `span.attach_eval` with the supplied evaluation context. The record is
    tagged with the sub-agent name so downstream filtering can isolate
    triage-only or responder-only results.

    Args:
        callback_context: ADK after-agent callback context.
        agent_name: Sub-agent identifier (e.g. `"triage_agent"`); used as a tag.
        profile_uid: UID of the eval profile registered on the prompt card.
        context: Evaluation context dict passed straight to `span.attach_eval`.
            Must contain the fields referenced by the prompt card's eval
            tasks (e.g. `query`, `response`, `tool_call_names`,
            `tool_call_trajectory`, `triage_route`).
        span_name: Name to give the child span that carries the eval record.
        tracer_name: Tracer namespace; usually scoped per sub-agent.
    """
    tracer = trace.get_tracer(tracer_name)
    with tracer.start_as_current_span(span_name) as span:
        span.attach_eval(
            profile_uid=profile_uid,
            context=context,
            session_id=session_id(callback_context),
            tags=["source=google_adk", f"agent={agent_name}"],
        )
