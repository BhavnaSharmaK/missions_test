---
name: espresso-ai
description: Use when working in espresso-ai templates or related Shipt AI agent services, including OpsML prompt/service cards, Scouter agent evaluations, Google ADK agent pipelines, FastAPI or A2A service surfaces, template customization, mise/uv verification, and Python engineering patterns for agentic applications.
---

# Espresso AI

Use this skill when modifying or explaining an Espresso AI template. It gives agents the repo-specific map for OpsML, Scouter, Google ADK, A2A, FastAPI, and local verification.

Optimize for users who just installed the repo and ask questions like:

- "Explain this repo to me."
- "How do I update this with my own custom agent?"
- "How do I write a new evaluation task?"
- "How do I test my evaluations?"

## First Reads

Start with these files before changing behavior:

- `AGENTS.md` for architecture and agent instructions.
- `README.md` for the current template workflow and commands.
- `app/agent/README.md` for the ADK pipeline, state keys, and eval contract.

Then inspect the files directly involved in the request. Do not assume the older `app/agents/hello_agent/` layout; this template uses `app/agent/`.

## Architecture Map

1. OpsML source of truth: `app/agent/opsmlspec.yaml` declares service metadata, prompt-card aliases, A2A skills, capabilities, deploy URLs, and healthcheck path. `app/agent/prompts/*.yaml` declares model, prompt text, and Scouter eval tasks.
2. Shared platform setup: `app/agent/shared/setup.py` loads the checked-in `app/agent/opsml_service/` artifacts through `AppState.from_path(...)`, builds the typed `Prompts` container, instruments Scouter, and exposes `teardown()`. Keep this lazy and side-effect controlled.
3. Google ADK behavior: `app/agent/google/agents/*.py` builds the `LlmAgent` sub-agents, tools, callbacks, and root `SequentialAgent`. Keep state keys aligned with `app/agent/google/agents/callbacks.py`.
4. Runtime surfaces: `app/agent/google/serve/fastapi_app.py` owns `/health`, `/chat`, `/metrics`, FastAPI lifespan, and request models. `app/agent/google/serve/a2a_app.py` builds the A2A `AgentCard` from OpsML metadata and exposes discovery, JSON-RPC, health, and metrics.
5. Packaging and verification: use `Dockerfile`, `infraspec.yaml`, and commands from `mise.toml`. Prefer `mise run ...` and `uv run ...` commands already defined by the repo.

## Working Rules

- Treat `app/agent/opsmlspec.yaml` and `app/agent/prompts/*.yaml` as the source of truth for agent identity, prompt cards, A2A skill metadata, and eval task definitions.
- Keep OpsML card aliases in `opsmlspec.yaml` consistent with `app.service[...]` lookups and the `Prompts` fields in `app/agent/shared/setup.py`.
- Add or change agent behavior in `app/agent/google/agents/*.py`; keep service concerns in `app/agent/google/serve/*.py`.
- Keep eval scenarios in `app/agent/shared/scenarios.jsonl` synchronized with prompt task expectations and emitted eval record context.
- Avoid live LLM, OpsML, Scouter, or network dependencies in default tests. Use `OPSML_OFFLINE=1` and `SCOUTER_OFFLINE=1` paths where possible.
- Write Python as explicit typed business logic: small functions, clear return shapes, deterministic tools, thin route handlers, and framework concerns at the edges.
- Use repo-defined verification commands. Do not invent new lint, format, type-check, or test commands unless the task is about tooling.

## References

Load only the reference needed for the task:

- [OpsML](references/opsml.md): prompt cards, agent cards, service specs, aliases, locking, and runtime loading.
- [Scouter Agent Evals](references/scouter-agent-evals.md): workflow vs scenario evaluation, eval records, aliases, task types, and Espresso eval contracts.
- [Google ADK](references/google-adk.md): SequentialAgent, LlmAgent, tools, callbacks, state keys, runners, FastAPI, and A2A wiring in this repo.
- [Verification](references/verification.md): setup, static checks, evals, runtime smoke tests, and common offline command patterns.

## Common User Intents

When asked to explain the repo, give the five-layer story: OpsML spec and prompts, shared setup, ADK pipeline, service surfaces, and deployment/verification. Name the concrete files and explain the `triage_agent -> responder_agent` flow.

When asked to customize the template with a new agent, walk through the owning files in order: `opsmlspec.yaml`, prompt YAML, `Prompts` in `shared/setup.py`, ADK agent module, `pipeline.py`, scenarios, tests, then `mise run agent:lock` and verification. See [OpsML](references/opsml.md) and [Google ADK](references/google-adk.md).

When asked to write a new evaluation task, identify whether it belongs to a prompt-card workflow eval or a scenario-level final-response eval. Prefer deterministic `Assertion` or `TraceAssertion` tasks before `LLMJudge`. See [Scouter Agent Evals](references/scouter-agent-evals.md).

When asked to test evaluations, use offline commands first: `mise run eval:google`, then the relevant runtime smoke check. See [Verification](references/verification.md).

## Change Discipline

For docs-only skill work, do not change application behavior, prompt text, OpsML specs, lock files, Docker, or deployment files. For implementation work, keep edits scoped to the layer that owns the behavior and update tests or scenarios when the contract changes.
