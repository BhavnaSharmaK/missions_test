"""A2A protocol surface for the Google ADK multi-agent template."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill
from prometheus_fastapi_instrumentator import Instrumentator
from pyshipt_opsml.scouter.transport import MockConfig
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from ...shared import get_agent_state, teardown
from ..agents import build_root_agent
from ..agents.pipeline import build_runner_for

AGENT_HOST = os.getenv("AGENT_HOST", "0.0.0.0")
AGENT_PORT = int(os.getenv("AGENT_PORT", "8000"))


def _protocol_binding(value: object) -> str:
    """Normalize OpsML protocol binding values for the A2A card."""
    text = str(value)
    if text == "ProtocolBinding.HttpJson":
        return "HTTP+JSON"
    if text == "ProtocolBinding.JsonRpc":
        return "JSONRPC"
    if text == "ProtocolBinding.Grpc":
        return "GRPC"
    return text


def _init_agent_state() -> None:
    scouter_offline = os.getenv("SCOUTER_OFFLINE") == "1"
    get_agent_state(
        transport_config=MockConfig() if scouter_offline else None,
    )


def _build_agent_card() -> AgentCard:
    """Build an A2A AgentCard from the OpsML AgentSpec.

    Returns:
        Agent card describing this service for A2A discovery.
    """
    _init_agent_state()
    state = get_agent_state()
    spec = state.app.service.agent_card()
    skills = [
        AgentSkill(
            id=s.id,
            name=s.name,
            description=s.description,
            tags=list(s.tags),
            input_modes=list(s.input_modes or []),
            output_modes=list(s.output_modes or []),
            examples=list(getattr(s, "examples", []) or []),
        )
        for s in spec.skills
    ]
    interfaces = [
        AgentInterface(
            transport=_protocol_binding(interface.protocol_binding),
            url=f"http://{AGENT_HOST}:{AGENT_PORT}",
        )
        for interface in spec.supported_interfaces
    ]
    preferred_interface = next(
        (interface for interface in interfaces if interface.transport == "JSONRPC"),
        interfaces[0],
    )
    return AgentCard(
        name=spec.name,
        description=spec.description,
        version=spec.version,
        url=preferred_interface.url,
        preferred_transport=preferred_interface.transport,
        additional_interfaces=interfaces,
        protocol_version="0.3.0",
        default_input_modes=list(spec.default_input_modes),
        default_output_modes=list(spec.default_output_modes),
        capabilities=AgentCapabilities(
            streaming=spec.capabilities.streaming,
            push_notifications=spec.capabilities.push_notifications,
        ),
        skills=skills,
    )


@asynccontextmanager
async def lifespan(app: Starlette) -> AsyncIterator[None]:
    """Bring up shared config and runner; tear down Scouter on exit.

    Args:
        app: Starlette app produced by to_a2a.

    Yields:
        Control to the running app once startup completes.
    """
    _init_agent_state()
    state = get_agent_state()
    root_agent = build_root_agent()
    runner, session_service = build_runner_for(root_agent)
    app.state.agent_state = state
    app.state.runner = runner
    app.state.session_service = session_service
    try:
        yield
    finally:
        teardown()


async def health(request: Request) -> JSONResponse:
    """Liveness check used by infraspec / load balancer.

    Args:
        request: Starlette request used to read app state.

    Returns:
        JSON response with status and OpsML agent name.
    """
    state = request.app.state.agent_state
    return JSONResponse({"status": "healthy", "agent": state.app.service.agent_card().name})


async def agent_card(request: Request) -> JSONResponse:
    """A2A discovery document for clients that read the well-known URL."""
    del request
    return JSONResponse(_build_agent_card().model_dump(by_alias=True, exclude_none=True))


async def message_send(request: Request) -> JSONResponse:
    """Fallback JSON-RPC endpoint used when ADK's A2A adapter is unavailable."""
    del request
    return JSONResponse(
        {
            "jsonrpc": "2.0",
            "error": {
                "code": -32601,
                "message": "A2A message/send requires google.adk.a2a.utils.agent_to_a2a runtime support.",
            },
            "id": None,
        },
        status_code=501,
    )


def _build_app() -> Starlette:
    """Build the Starlette A2A app.

    Returns:
        Starlette app exposing A2A endpoints, health, and metrics.
    """
    card = _build_agent_card()
    root_agent = build_root_agent()
    runner, _ = build_runner_for(root_agent)
    try:
        from google.adk.a2a.utils.agent_to_a2a import to_a2a
    except ModuleNotFoundError as exc:
        if exc.name and not exc.name.startswith("google.adk.a2a"):
            raise
        starlette_app = Starlette(
            routes=[
                Route("/", message_send, methods=["POST"]),
                Route("/.well-known/agent-card.json", agent_card, methods=["GET"]),
                Route("/health", health, methods=["GET"]),
            ],
            lifespan=lifespan,
        )
    else:
        starlette_app = to_a2a(
            agent=root_agent,
            host=AGENT_HOST,
            port=AGENT_PORT,
            agent_card=card,
            runner=runner,
            lifespan=lifespan,
        )
        starlette_app.routes.append(Route("/health", health, methods=["GET"]))
    Instrumentator(excluded_handlers=["/health"]).instrument(starlette_app).expose(starlette_app)
    return starlette_app


app = _build_app()
