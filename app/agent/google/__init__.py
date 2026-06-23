"""Google ADK multi-agent template."""

from .agents import OneShotAgentService, build_one_shot_service, build_root_agent

__all__ = [
    "OneShotAgentService",
    "build_one_shot_service",
    "build_root_agent",
]
