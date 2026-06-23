"""Shared OpsML AppState + typed prompt container.

This module is the seam between the OpsML/Scouter platform and the agent code.
It has no framework coupling — no ADK, no eval imports.

Callers are responsible for passing the appropriate Scouter `transport_config`
at startup (e.g., `MockConfig()` for evaluation/test use). OpsML local startup
mode is controlled by `OPSML_OFFLINE=1`, which is read by AppState itself.
The singleton is cleared by `teardown()` at process exit.
"""

from __future__ import annotations

from typing import Any, cast

from pydantic import BaseModel, ConfigDict
from pyshipt_opsml import PromptCard
from pyshipt_opsml.app import AppState
from pyshipt_opsml.scouter import ScouterQueue
from pyshipt_opsml.scouter.tracing import BatchConfig
from pyshipt_opsml.scouter.transport import GrpcConfig, MockConfig

from .config import config

APP_NAME = "espresso_ai_agent"
TransportConfig = GrpcConfig | MockConfig

_config: AgentState | None = None


class Prompts(BaseModel):
    """Typed container for the multi-agent prompt cards.

    Add a new field per sub-agent prompt; populate it in `get_agent_state`.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)
    triage: PromptCard
    responder: PromptCard

    @property
    def responder_eval_profile_uid(self) -> str:
        assert self.responder.eval_profile
        return self.responder.eval_profile.config.uid

    @property
    def triage_eval_profile_uid(self) -> str:
        assert self.triage.eval_profile
        return self.triage.eval_profile.config.uid


class AgentState(BaseModel):
    """Process-wide shared configuration for the agent template.

    Attributes:
        app: OpsML AppState managing prompts, queue, and instrumentation.
        prompts: Typed container holding every PromptCard registered in opsmlspec.yaml.
    """

    app: AppState
    prompts: Prompts

    model_config = ConfigDict(arbitrary_types_allowed=True)

    @property
    def queue(self) -> ScouterQueue:
        return self.app.queue

    @property
    def model_kwargs(self) -> dict[str, str | None]:
        return {
            "api_key": config.genai_api_key,
            "base_url": config.genai_gateway_url,
            "custom_llm_provider": "openai",
        }

    @property
    def responder_model_name(self) -> str:
        return self.prompts.responder.prompt.model

    @property
    def responder_eval_profile_uid(self) -> str:
        return self.prompts.responder_eval_profile_uid

    @property
    def responder_instruction(self) -> str:
        return self.prompts.responder.prompt.message.text

    @property
    def triage_model_name(self) -> str:
        return self.prompts.triage.prompt.model

    @property
    def triage_eval_profile_uid(self) -> str:
        return self.prompts.triage_eval_profile_uid

    @property
    def triage_instruction(self) -> str:
        return self.prompts.triage.prompt.message.text


def get_agent_state(
    *,
    transport_config: TransportConfig | None = None,
) -> AgentState:
    """Return the process-wide AgentState, building it on first call.

    Subsequent calls return the cached singleton regardless of arguments —
    callers must set up transport before the first call.

    Args:
        transport_config: Scouter transport to use. Pass `MockConfig()` for
            offline/test use. `None` uses the default gRPC transport.

    Returns:
        Cached `AgentState` singleton.
    """
    global _config
    if _config is None:
        app = AppState.from_spec(
            path=config.app_path.resolve(),
            transport_config=cast(Any, transport_config),
        )
        app.instrument(batch_config=BatchConfig(scheduled_delay_ms=200))
        prompts = Prompts(
            triage=cast(PromptCard, app.service["triage_prompt"]),
            responder=cast(PromptCard, app.service["responder_prompt"]),
        )
        _config = AgentState(app=app, prompts=prompts)
    return _config


def teardown() -> None:
    """Flush the Scouter queue and clear the cached AppState.

    Safe to call when `get_agent_state` was never called (logs nothing).
    """
    global _config
    if _config is None:
        return
    _config.app.shutdown()
    _config = None
