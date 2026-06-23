"""Static config asserts on prompts, opsmlspec, scenarios, and importability."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
PROMPTS_DIR = REPO_ROOT / "app" / "agent" / "prompts"
OPSMLSPEC = REPO_ROOT / "app" / "agent" / "opsmlspec.yaml"
SCENARIOS = REPO_ROOT / "app" / "agent" / "shared" / "scenarios.jsonl"


def _load_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text())


def test_triage_prompt_shape() -> None:
    data = _load_yaml(PROMPTS_DIR / "triage.yaml")
    assert data["name"] == "triage_prompt"
    assert data["evaluation"]["alias"] == "triage_evaluation"
    ids = {task["id"] for task in data["evaluation"]["tasks"]}
    assert ids == {
        "classify_request_tool_called",
        "triage_route_valid",
        "classify_tool_span_emitted",
        "triage_latency_budget",
    }


def test_responder_prompt_shape() -> None:
    data = _load_yaml(PROMPTS_DIR / "responder.yaml")
    assert data["name"] == "responder_prompt"
    assert data["evaluation"]["alias"] == "responder_evaluation"
    ids = {task["id"] for task in data["evaluation"]["tasks"]}
    assert ids == {
        "response_is_string",
        "branch_tool_called",
        "tool_call_trajectory_matches",
        "responder_latency_budget",
        "quality_judge",
    }


def test_opsmlspec_lists_two_cards() -> None:
    data = _load_yaml(OPSMLSPEC)
    aliases = [card["alias"] for card in data["service"]["cards"]]
    assert aliases == ["triage_prompt", "responder_prompt"]


def test_scenarios_unchanged() -> None:
    lines = [json.loads(line) for line in SCENARIOS.read_text().splitlines() if line.strip()]
    ids = {scenario["id"] for scenario in lines}
    assert ids == {"plan_weeknight_dinner", "debug_api_timeout"}
    for scenario in lines:
        assert scenario["max_turns"] == 4
        assert scenario["termination_signal"] == "DONE"


def test_pipeline_module_importable() -> None:
    from app.agent.google.agents.pipeline import build_root_agent

    agent = build_root_agent()
    assert agent.name == "espresso_ai_pipeline"
    assert len(agent.sub_agents) == 2


def test_simulated_user_agent_constructible() -> None:
    from app.agent.google.evaluation.user_agent import SimulatedUserAgent

    sim = SimulatedUserAgent()
    assert sim is not None
