# OpsML Reference

OpsML gives Espresso templates a versioned service boundary for prompts, agent metadata, deployment metadata, and Scouter instrumentation. The agent framework handles inference; OpsML makes the prompt and agent definitions reproducible across local, CI, staging, and production.

## Espresso Files

- `app/agent/opsmlspec.yaml`: service name, space, type, prompt-card aliases, A2A agent spec, deploy URLs, and healthcheck.
- `app/agent/prompts/triage.yaml`: triage prompt card, model, instruction, eval alias, and tasks.
- `app/agent/prompts/responder.yaml`: responder prompt card, model, instruction, eval alias, and tasks.
- `app/agent/shared/setup.py`: runtime loader for the checked-in `app/agent/opsml_service/` artifacts.
- `app/agent/opsml_service/`: generated service artifacts loaded by `AppState.from_path(...)`.

## Spec Pattern

`opsmlspec.yaml` separates runtime prompt dependencies from A2A agent metadata:

- `service.cards[]` lists registry cards loaded into `AppState.service`.
- Each card `alias` must match Python lookups in `app/agent/shared/setup.py`.
- `service.agent` describes the A2A-facing agent card: name, description, version, capabilities, input/output modes, skills, examples, and supported interfaces.
- `deploy[]` defines environment URLs and the healthcheck path used by deployment tooling.

When adding a prompt-backed sub-agent:

1. Add `app/agent/prompts/<name>.yaml`.
2. Register it under `service.cards` in `app/agent/opsmlspec.yaml`.
3. Add a field to `Prompts` in `app/agent/shared/setup.py`.
4. Populate that field from `app.service["<alias>"]`.
5. Build the ADK agent from the prompt card in `app/agent/google/agents/<name>.py`.
6. Add it to the root pipeline in `app/agent/google/agents/pipeline.py`.

## Custom Agent Checklist

Use this path when a user asks how to replace the demo behavior with their own agent:

1. Rename the service metadata in `app/agent/opsmlspec.yaml`: `name`, `metadata.description`, `service.agent.name`, `service.agent.description`, skills, examples, supported interfaces, and deploy URLs.
2. Replace or add prompt cards under `app/agent/prompts/`. Keep each prompt's `evaluation.alias` aligned with the Python emitter that queues its records.
3. Update `service.cards` aliases in `opsmlspec.yaml`.
4. Update `Prompts` in `app/agent/shared/setup.py` so every alias is loaded through `app.service["<alias>"]`.
5. Implement the agent/tool behavior in `app/agent/google/agents/` and wire it in `pipeline.py`.
6. Update `app/agent/shared/scenarios.jsonl` to reflect user-facing expected outcomes.
7. Run `mise run agent:lock` when generated OpsML service artifacts should be refreshed.
8. Run `mise run lints:opsml`, `mise run test:unit`.

## Prompt Cards

Prompt cards are framework-agnostic containers for LLM workflow configuration. In Espresso, each prompt YAML usually includes:

- `space` and `name` for registry identity.
- `prompt.model` and `prompt.provider`.
- `prompt.messages` for the instruction loaded by the ADK `LlmAgent`.
- `evaluation.alias`, config, alerting, and Scouter tasks.

The local ADK code currently reads `config.prompts.<name>.prompt.model` for LiteLLM and `config.prompts.<name>.prompt.message.text` for instructions. Keep prompt shape changes compatible with that runtime access pattern.

## Runtime Loading

`app/agent/shared/setup.py` owns the OpsML runtime boundary:

- `AppState.from_path(path=_SERVICE_DIR, transport_config=...)` loads generated service artifacts.
- `app.instrument(...)` initializes Scouter instrumentation.
- `Prompts` is a typed container for prompt cards.
- `get_agent_state(...)` caches the process-wide app state.
- `teardown()` flushes Scouter and clears the singleton.

Do not call `get_agent_state()` casually at import time in new modules. Build agents and services through existing factories so tests can control offline transport and lifecycle.

## Commands

- `mise run agent:lock`: register the service from `app/agent/opsmlspec.yaml` and refresh checked-in service artifacts.
- `mise run lints:opsml`: validate OpsML configuration with `pyshipt_opsml validate`.

Use `mise run agent:lock` when changing specs, prompt card registration, or generated service artifacts. Use `lints:opsml` after changes that could affect spec or prompt-card validity.

## Common Failure Modes

- Alias mismatch: `service.cards[].alias` does not match `app.service["..."]` in `setup.py`.
- Prompt container drift: `Prompts` lacks a field for a new card or still references a removed card.
- Generated artifacts are stale after spec or prompt registration changes.
- A2A skill metadata in `opsmlspec.yaml` no longer matches the actual service behavior.
- Runtime loading happens before tests set `OPSML_OFFLINE`, `SCOUTER_OFFLINE`, or mock transport.
