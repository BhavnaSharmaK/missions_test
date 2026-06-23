"""Eval orchestrator entry point for the SequentialAgent root."""

from __future__ import annotations

import asyncio
import contextvars
import os
from collections.abc import Coroutine
from pathlib import Path

from google.genai import types
from pyshipt_logging import ShiptLogging
from pyshipt_opsml.scouter.evaluate import EvalOrchestrator, EvalScenario, EvalScenarios
from pyshipt_opsml.scouter.transport import MockConfig

from ...shared import APP_NAME, get_agent_state, teardown
from ..agents import build_root_agent
from ..agents.callbacks import QUERY_STATE_KEY
from ..agents.pipeline import _fallback_response, build_runner_for, run_agent_turn
from .user_agent import SimulatedUserAgent

_SCENARIOS_PATH = Path(__file__).resolve().parent.parent.parent / "shared" / "scenarios.jsonl"

_logger = ShiptLogging.get_logger(__name__)


class GoogleEvalOrchestrator(EvalOrchestrator):
    """Bridge the sync eval runner to one persistent ADK async runtime."""

    def __init__(self) -> None:
        """Build runner, session service, and simulated-user agent."""
        state = get_agent_state()
        self._runner = asyncio.Runner()
        self._sim_user = SimulatedUserAgent(run_sync=self._run_sync)
        super().__init__(
            queue=state.queue,
            scenarios=EvalScenarios.from_path(_SCENARIOS_PATH),
            simulated_user_fn=self._sim_user.turn_factory("__default__"),
        )
        self._adk_runner, self._session_service = build_runner_for(build_root_agent())

    def _run_sync(self, coro: Coroutine[object, object, str]) -> str:
        """Run an async eval coroutine on the orchestrator's event loop.

        Args:
            coro: Coroutine to execute.

        Returns:
            Coroutine result.
        """
        return self._runner.run(coro, context=contextvars.copy_context())

    def execute_agent_turn(self, scenario: EvalScenario, message: str) -> str:
        """Run one turn against the SequentialAgent.

        Args:
            scenario: Scenario currently under evaluation.
            message: Current user message.

        Returns:
            Agent response text.
        """
        self.simulated_user_fn = self._sim_user.turn_factory(scenario.id)
        return self._run_sync(self._run_one(message))

    async def _run_one(self, query: str) -> str:
        """Run one ADK invocation for the eval orchestrator.

        Args:
            query: User message for this turn.

        Returns:
            Final response text.
        """
        session = await self._session_service.create_session(
            app_name=APP_NAME,
            user_id="eval_user",
            state={QUERY_STATE_KEY: query},
        )
        message = types.Content(role="user", parts=[types.Part(text=query)])
        try:
            response = await run_agent_turn(
                self._adk_runner,
                user_id="eval_user",
                session_id=session.id,
                message=message,
                query=query,
            )
        except Exception:
            _logger.exception("Error running agent turn for query: %s", query)
            response = _fallback_response(query)
        return response

    def close(self) -> None:
        """Close the asyncio runner after evaluation completes."""
        self._sim_user.close()
        self._runner.close()


def main() -> None:
    """Run evals and print scenario tables."""
    scouter_offline = os.getenv("SCOUTER_OFFLINE") == "1"
    get_agent_state(
        transport_config=MockConfig() if scouter_offline else None,
    )
    orchestrator = GoogleEvalOrchestrator()
    try:
        results = orchestrator.run()
        print(
            f"\nScenarios : {results.metrics.total_scenarios}  "
            f"Passed    : {results.metrics.passed_scenarios}  "
            f"Pass rate : {results.metrics.overall_pass_rate:.0%}"
        )
        results.as_table(show_workflow=True)
        results.agent_summary_table()
        for scenario_id in ("plan_weeknight_dinner", "debug_api_timeout"):
            print(f"\nDetail for '{scenario_id}':")
            detail = results.get_scenario_detail(scenario_id)
            detail.traces_as_table()
            detail.tasks_as_table()
            detail.agent_results_as_table(show_tasks=True)
    finally:
        orchestrator.close()
        teardown()


if __name__ == "__main__":
    main()
