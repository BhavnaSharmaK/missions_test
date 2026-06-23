"""ADK Web UI surface for the Google ADK multi-agent template."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from google.adk.agents import BaseAgent
from google.adk.cli.fast_api import get_fast_api_app
from google.adk.cli.utils.base_agent_loader import BaseAgentLoader
from prometheus_fastapi_instrumentator import Instrumentator
from pyshipt_opsml.scouter.transport import MockConfig

from ...shared import get_agent_state, teardown
from ..agents import build_root_agent
from ..agents.pipeline import ROOT_AGENT_NAME

AGENT_HOST = os.getenv("AGENT_HOST", "0.0.0.0")
AGENT_PORT = int(os.getenv("AGENT_PORT", "8000"))


class EspressoAgentLoader(BaseAgentLoader):
    """Single-agent loader: hands ADK Web the in-process root agent.

    Skips ADK's filesystem agent discovery so `build_root_agent()` stays the
    single source of truth.
    """

    def list_agents(self) -> list[str]:
        return [ROOT_AGENT_NAME]

    def load_agent(self, agent_name: str) -> BaseAgent:
        if agent_name != ROOT_AGENT_NAME:
            raise ValueError(f"unknown agent: {agent_name!r}")
        return build_root_agent()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Bring up shared config; tear down Scouter on exit.

    Mirrors `fastapi_app.lifespan` and `a2a_app.lifespan` so all three serve
    modules share one startup path.

    Args:
        app: FastAPI application produced by `get_fast_api_app`.

    Yields:
        Control to the running app once startup completes.
    """
    scouter_offline = os.getenv("SCOUTER_OFFLINE") == "1"
    state = get_agent_state(
        transport_config=MockConfig() if scouter_offline else None,
    )
    app.state.agent_state = state
    try:
        yield
    finally:
        teardown()


def _build_app() -> FastAPI:
    """Build the ADK Web FastAPI app.

    Returns:
        FastAPI app exposing the ADK Web UI, ADK REST surface, `/health`,
        and `/metrics`.
    """
    # `agents_dir` is required even with a custom loader.
    agents_dir = str(Path(__file__).resolve().parent.parent)
    app = get_fast_api_app(
        agents_dir=agents_dir,
        agent_loader=EspressoAgentLoader(),
        web=True,
        host=AGENT_HOST,
        port=AGENT_PORT,
        lifespan=lifespan,
    )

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

    Instrumentator(excluded_handlers=["/health"]).instrument(app).expose(app)
    return app


app = _build_app()
