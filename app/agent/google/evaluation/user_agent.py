"""ADK-based simulated user agent used by the eval orchestrator."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pyshipt_logging import ShiptLogging

from ...shared import get_agent_state

_SIM_USER_NAME = "simulated_user"
_SIM_USER_APP_NAME = "espresso_ai_simulated_user"

_logger = ShiptLogging.get_logger(__name__)


def _instruction(persona: str) -> str:
    """Build the simulated user's system instruction.

    Args:
        persona: Natural language persona for the simulated user.

    Returns:
        System instruction text for the user simulator.
    """
    return (
        f"You are simulating a user with this persona: {persona}.\n"
        "Read the conversation history. Reply as the user would in one short paragraph.\n"
        "When the agent's most recent answer fully addresses your goal, end your reply with DONE.\n"
        "If you still need clarification or a follow-up, do not include DONE.\n"
    )


class SimulatedUserAgent:
    """Replaces heuristic simulated turns with a real ADK LlmAgent."""

    def __init__(
        self,
        persona: str = "a curious data scientist",
        *,
        run_sync: Callable[[Coroutine[Any, Any, str]], str] | None = None,
    ) -> None:
        """Build the underlying LlmAgent and persistent runner.

        Args:
            persona: Default persona used for simulated user behavior.
            run_sync: Optional sync bridge for async turns. The eval
                orchestrator passes its process-wide asyncio runner here so
                the evaluated agent and simulated user share one event loop.
        """
        state = get_agent_state()
        model_name = state.prompts.responder.prompt.model
        self._agent = LlmAgent(
            name=_SIM_USER_NAME,
            model=LiteLlm(model=model_name, **state.model_kwargs),
            description="Simulates a user driving the agent under evaluation.",
            instruction=_instruction(persona),
        )
        self._session_service = InMemorySessionService()
        self._runner = Runner(
            agent=self._agent,
            app_name=_SIM_USER_APP_NAME,
            session_service=self._session_service,
        )
        if run_sync:
            self._owned_async_runner = None
            self._run_sync = run_sync
        else:
            self._owned_async_runner = asyncio.Runner()
            self._run_sync = self._owned_async_runner.run
        self._sessions: dict[str, str] = {}

    async def _ensure_session(self, scenario_id: str) -> str:
        """Create or reuse the simulator session for a scenario.

        Args:
            scenario_id: Scenario id used as the session key.

        Returns:
            ADK session id for this simulated user scenario.
        """
        if scenario_id in self._sessions:
            return self._sessions[scenario_id]
        session = await self._session_service.create_session(
            app_name=_SIM_USER_APP_NAME,
            user_id=f"sim_user::{scenario_id}",
            state={},
        )
        self._sessions[scenario_id] = session.id
        return session.id

    async def _turn_async(self, scenario_id: str, agent_response: Any) -> str:
        """Run one simulated user turn.

        Args:
            scenario_id: Scenario id used to scope simulator history.
            agent_response: Latest response from the agent under evaluation.

        Returns:
            Simulated user's next message.
        """
        session_id = await self._ensure_session(scenario_id)
        message = types.Content(role="user", parts=[types.Part(text=str(agent_response))])
        last_text = ""
        try:
            async for event in self._runner.run_async(
                user_id=f"sim_user::{scenario_id}",
                session_id=session_id,
                new_message=message,
            ):
                if event.is_final_response() and event.content and event.content.parts:
                    for part in event.content.parts:
                        if part.text:
                            last_text = part.text
        except Exception:
            _logger.exception("Error running simulated user turn for scenario: %s", scenario_id)
        return last_text or "DONE"

    def turn_factory(self, scenario_id: str) -> Callable[[str, Any, list[dict[str, Any]]], str]:
        """Build a simulated_user_fn-compatible callable.

        Args:
            scenario_id: Stable id used to scope the session.

        Returns:
            Callable matching EvalOrchestrator simulated user signature.
        """

        def _turn(initial_query: str, agent_response: Any, history: list[dict[str, Any]]) -> str:
            del initial_query, history
            return self._run_sync(self._turn_async(scenario_id, agent_response))

        return _turn

    def close(self) -> None:
        """Close the simulated user's persistent asyncio runner."""
        if self._owned_async_runner:
            self._owned_async_runner.close()
