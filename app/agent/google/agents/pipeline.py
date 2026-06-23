"""SequentialAgent pipeline, runner factory, and one-shot service wrapper."""

from __future__ import annotations

from google.adk.agents import SequentialAgent
from google.adk.runners import RunConfig, Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pyshipt_logging import ShiptLogging
from pyshipt_opsml.scouter import trace

from ...shared import APP_NAME
from .callbacks import QUERY_STATE_KEY
from .responder import build_responder_agent
from .triage import build_triage_agent

_logger = ShiptLogging.get_logger(__name__)

ROOT_AGENT_NAME = "espresso_ai_pipeline"

# Expected path is 4 LLM calls (one per sub-agent + one per branch tool turn).
# Budget 6 allows a single repair turn without letting infinite tool loops
# silently inflate cost or latency.
MAX_LLM_CALLS_PER_TURN = 6

# Session state-key contract:
#   state["temp:query"]            -> set by the runner per request
#   state["temp:tool_calls"]       -> appended by every after_tool_callback
#   state["temp:triage_route"]     -> written by classify_request
#   state["temp:triage_response"]  -> triage agent's output_key
#   state["temp:final_response"]   -> responder agent's output_key


def build_runner_for(
    agent: SequentialAgent,
    *,
    app_name: str = APP_NAME,
) -> tuple[Runner, InMemorySessionService]:
    """Build a Runner + InMemorySessionService bound to the given agent.

    Centralised here so the FastAPI lifespan, the A2A lifespan, the one-shot
    CLI service, and the eval orchestrator all share one construction path.

    Args:
        agent: Root agent to drive (typically a `SequentialAgent`).
        app_name: ADK app name; defaults to the project-wide `APP_NAME`.

    Returns:
        Tuple of `(Runner, InMemorySessionService)`.
    """
    session_service = InMemorySessionService()
    runner = Runner(agent=agent, app_name=app_name, session_service=session_service)
    return runner, session_service


def build_root_agent() -> SequentialAgent:
    """Build the root SequentialAgent: triage -> responder.

    Returns:
        A `SequentialAgent` ready to be passed to `build_runner_for(...)`.
    """
    return SequentialAgent(
        name=ROOT_AGENT_NAME,
        sub_agents=[build_triage_agent(), build_responder_agent()],
    )


async def run_agent_turn(
    runner: Runner,
    *,
    user_id: str,
    session_id: str,
    message: types.Content,
    query: str,
) -> str:
    """Run one ADK turn inside one Scouter request span.

    The request span is the parent for all tool and callback spans created by
    sub-agents during this invocation, so triage and responder records share a
    trace id for the same ADK session.
    """
    tracer = trace.get_tracer("evaluate.agent.google.request")
    response = ""
    with tracer.start_as_current_span("agent.request") as span:
        span.set_attribute("adk.session_id", session_id)
        span.set_attribute("adk.user_id", user_id)
        span.set_attribute("agent.query", query)
        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=message,
            run_config=RunConfig(max_llm_calls=MAX_LLM_CALLS_PER_TURN),
        ):
            if event.is_final_response() and event.content and event.content.parts:
                for part in event.content.parts:
                    if part.text:
                        response = part.text
    return response


class OneShotAgentService:
    """Drives one query through the SequentialAgent root.

    Used by the CLI (`__main__`) and any caller that wants a single shot
    without standing up the FastAPI lifespan.
    """

    def __init__(self) -> None:
        """Construct runner and session service for a fresh root agent."""
        self._runner, self._session_service = build_runner_for(build_root_agent())

    async def run(self, query: str) -> str:
        """Run one request end-to-end.

        Args:
            query: Natural language query.

        Returns:
            Final response text, or a hardcoded fallback when the model is
            unavailable (e.g. no API key and offline mode).
        """
        session = await self._session_service.create_session(
            app_name=APP_NAME,
            user_id="cli_user",
            state={QUERY_STATE_KEY: query},
        )
        message = types.Content(role="user", parts=[types.Part(text=query)])
        try:
            response = await run_agent_turn(
                self._runner,
                user_id="cli_user",
                session_id=session.id,
                message=message,
                query=query,
            )
        except Exception:
            _logger.exception("Error running agent turn for query: %s", query)
            return _fallback_response(query)
        return response or _fallback_response(query)


def build_one_shot_service() -> OneShotAgentService:
    """Default service factory for `__main__` CLI invocation."""
    return OneShotAgentService()


def _fallback_response(query: str) -> str:
    lowered = query.lower()
    if "dinner" in lowered:
        return "Use one protein, one vegetable, and one starch. I can refine with your pantry."
    if "timeout" in lowered:
        return "Check timeout values, retry policy, and dependency latency."
    return "Fallback response because the model backend is unavailable."
