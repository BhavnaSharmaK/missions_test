"""CLI entry point for the Google ADK multi-agent template.

Usage:
    python -m app.agent.google "your query"

Set `SCOUTER_OFFLINE=1` to swap the Scouter transport for `MockConfig`, which
lets the CLI run without a live Scouter gRPC endpoint.

The module is also importable: pass a custom `service_factory` / `teardown_fn`
to `main(...)` to drive the same CLI flow against a fake agent (used in tests).
"""

from __future__ import annotations

import argparse
import asyncio
import os
from collections.abc import Callable, Sequence
from typing import Protocol

DEFAULT_QUERY = "Help me validate the Google agent smoke run. Say hello and list the tools you have access to."


class AgentService(Protocol):
    """Minimal contract for anything driven by the CLI.

    Any object exposing an `async def run(query: str) -> str` satisfies this
    protocol. The default factory returns a `OneShotAgentService` from
    `app.agent.google.agents.pipeline`.
    """

    async def run(self, query: str) -> str:
        """Run one request end-to-end and return the final response text."""
        ...


ServiceFactory = Callable[[], AgentService]
TeardownFn = Callable[[], None]


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments.

    Args:
        argv: Optional argv override; defaults to `sys.argv[1:]`.

    Returns:
        Namespace with a single `query` attribute.
    """
    parser = argparse.ArgumentParser(description="Run the Google ADK agent from the CLI.")
    parser.add_argument(
        "query",
        nargs="?",
        default=DEFAULT_QUERY,
        help="Query to send to the agent. Defaults to a smoke-test query.",
    )
    return parser.parse_args(argv)


async def _run_query(query: str, service_factory: ServiceFactory) -> str:
    """Build a fresh agent service and run one query through it.

    Args:
        query: Natural language query.
        service_factory: Factory producing an `AgentService`-compatible object.

    Returns:
        The agent's final response text.
    """
    service = service_factory()
    return await service.run(query)


def main(
    argv: Sequence[str] | None = None,
    *,
    service_factory: ServiceFactory | None = None,
    teardown_fn: TeardownFn | None = None,
) -> None:
    """CLI entry point.

    On the default path:

    1. Reads `SCOUTER_OFFLINE` to decide whether to use `MockConfig` or the
       default gRPC transport.
    2. Initializes the process-wide `AgentState` via `get_agent_state`.
    3. Builds a one-shot agent service via `build_one_shot_service`.
    4. Runs the query and prints the response.
    5. Flushes Scouter on exit via `teardown`.

    `service_factory` and `teardown_fn` are injectable so tests can swap in
    fakes without standing up OpsML.

    Args:
        argv: Optional argv override; defaults to `sys.argv[1:]`.
        service_factory: Optional factory used in place of the default
            `OneShotAgentService` builder.
        teardown_fn: Optional teardown hook used in place of `shared.teardown`.
    """
    args = _parse_args(argv)

    if service_factory is None:
        from pyshipt_opsml.scouter.transport import MockConfig

        from ..shared import get_agent_state
        from .agents.pipeline import build_one_shot_service

        scouter_offline = os.getenv("SCOUTER_OFFLINE") == "1"
        get_agent_state(
            transport_config=MockConfig() if scouter_offline else None,
        )
        service_factory = build_one_shot_service

    if teardown_fn is None:
        from ..shared import teardown

        teardown_fn = teardown

    try:
        print(asyncio.run(_run_query(args.query, service_factory)))
    finally:
        teardown_fn()


if __name__ == "__main__":
    main()
