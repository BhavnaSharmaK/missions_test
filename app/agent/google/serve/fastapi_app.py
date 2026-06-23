"""Traditional FastAPI surface for the Google ADK multi-agent template.

Owns the agent lifecycle in `lifespan`: builds the SequentialAgent, the runner,
and the session service at startup; flushes Scouter on shutdown.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from google.genai import types
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel
from pyshipt_logging import ShiptLogging
from pyshipt_opsml.scouter.transport import MockConfig

from ...shared import APP_NAME, get_agent_state, teardown
from ..agents import build_root_agent
from ..agents.callbacks import QUERY_STATE_KEY
from ..agents.pipeline import _fallback_response, build_runner_for, run_agent_turn

_logger = ShiptLogging.get_logger(__name__)


class AgentRequest(BaseModel):
    """Inbound /chat payload."""

    query: str


class AgentResponse(BaseModel):
    """Outbound /chat payload."""

    response: str


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Bring up shared config, agent, and runner; tear down Scouter on exit.

    Args:
        app: FastAPI application instance.

    Yields:
        Control to the running app once startup completes.
    """
    scouter_offline = os.getenv("SCOUTER_OFFLINE") == "1"
    state = get_agent_state(
        transport_config=MockConfig() if scouter_offline else None,
    )
    runner, session_service = build_runner_for(build_root_agent())
    app.state.agent_state = state
    app.state.runner = runner
    app.state.session_service = session_service
    try:
        yield
    finally:
        teardown()


app = FastAPI(title="Espresso AI Google ADK Agent", lifespan=lifespan)
Instrumentator(excluded_handlers=["/health"]).instrument(app).expose(app)


@app.get("/health")
async def health(request: Request) -> dict[str, str]:
    """Liveness check used by infraspec / load balancer.

    Args:
        request: FastAPI request used to read app state.

    Returns:
        Health payload with status and OpsML agent name.
    """
    state = request.app.state.agent_state
    name = state.app.service.agent_card().name
    return {"status": "healthy", "agent": name}


@app.post("/chat", response_model=AgentResponse)
async def chat(request: Request, payload: AgentRequest) -> AgentResponse:
    """Drive one request through the SequentialAgent and return final text.

    Args:
        request: FastAPI request used to read app state.
        payload: Inbound query.

    Returns:
        AgentResponse with the final response text.
    """
    runner = request.app.state.runner
    session_service = request.app.state.session_service
    session = await session_service.create_session(
        app_name=APP_NAME,
        user_id="api_user",
        state={QUERY_STATE_KEY: payload.query},
    )
    message = types.Content(role="user", parts=[types.Part(text=payload.query)])
    try:
        response = await run_agent_turn(
            runner,
            user_id="api_user",
            session_id=session.id,
            message=message,
            query=payload.query,
        )
    except Exception:
        _logger.exception("Error running agent turn for query: %s", payload.query)
        response = _fallback_response(payload.query)
    return AgentResponse(response=response)
