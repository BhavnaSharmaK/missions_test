# AGENTS.md

This file is the always-read orientation guide for humans and coding agents working
in this repository. Keep it concise. For deeper task-specific guidance, use the
repo-local Espresso skill at `.github/skills/espresso-ai/SKILL.md`.

---

## What This Is

`espresso-ai` is Shipt's template for building AI agent services on the AI Platform
stack. It wires Google ADK to OpsML prompt and agent cards, Scouter/DataDog tracing
and evaluations, FastAPI, A2A, Docker, and Harness deployment.

The current template ships a small multi-agent Google ADK pipeline:

```text
user query
    |
    v
SequentialAgent("espresso_ai_pipeline")
    |-- triage_agent
    |     tool: classify_request
    |     emits: triage_evaluation
    |
    `-- responder_agent
          tools: plan_weeknight_dinner, debug_api_timeout
          emits: responder_evaluation
    |
    v
final response
```

The included behavior is intentionally narrow: classify a request as `dinner` or
`timeout`, call the matching domain tool, and return a concise answer. Replace the
spec, prompts, tools, eval scenarios, and deployment metadata with your product
behavior.

## Use The Espresso Skill

For common installed-repo questions, load `.github/skills/espresso-ai/SKILL.md`.
It gives task-specific guidance for:

- Explaining the repo to a new user.
- Updating the template with a custom agent.
- Writing new Scouter evaluation tasks.
- Testing evaluations and runtime surfaces.

`AGENTS.md` should stay as orientation. The skill and its references carry the
longer workflows.

---

## The 5 Layers

Everything in this codebase fits into five layers. Follow these files in order.

### Step 1 - Declare The Agent

**Files:** `app/agent/opsmlspec.yaml`, `app/agent/prompts/*.yaml`

`app/agent/opsmlspec.yaml` declares the service identity, prompt-card aliases, A2A
agent metadata, skills, capabilities, supported interfaces, deploy URLs, and
healthcheck path.

Prompt YAML files declare model configuration, prompt text, and Scouter evaluation
tasks:

- `app/agent/prompts/triage.yaml` owns the triage prompt and `triage_evaluation`.
- `app/agent/prompts/responder.yaml` owns the responder prompt and `responder_evaluation`.

The `service.cards[].alias` values in `opsmlspec.yaml` must match `app.service[...]`
lookups in `app/agent/shared/setup.py`.

### Step 2 - Load OpsML And Scouter

**File:** `app/agent/shared/setup.py`

`get_agent_state()` is the boundary between platform setup and agent behavior. It:

- Loads checked-in service artifacts from `app/agent/opsml_service` with `AppState.from_path(...)`.
- Builds the typed `Prompts` container.
- Initializes Scouter instrumentation and exposes the shared queue.
- Caches process-wide config until `teardown()` flushes and clears it.

Keep setup lazy and lifecycle controlled. Callers choose the Scouter transport before
first initialization, usually by passing `MockConfig()` when `SCOUTER_OFFLINE=1`.

### Step 3 - Build The ADK Pipeline

**Files:** `app/agent/google/agents/*.py`

`app/agent/google/agents/pipeline.py` builds the root `SequentialAgent` and shared
runner factory. The root pipeline runs `build_triage_agent()` and then
`build_responder_agent()`.

Sub-agent modules own their tools, `LlmAgent` construction, callbacks, and eval
record emission:

- `triage.py`: `classify_request`, route state, `triage_evaluation`.
- `responder.py`: branch tools, final response state, `responder_evaluation`.
- `callbacks.py`: shared state keys, tool-call capture, final-text extraction.

State keys are part of the contract:

| Key              | Owner                                             |
| ---------------- | ------------------------------------------------- |
| `query`          | Set when the ADK session is created.              |
| `tool_calls`     | Appended by every sub-agent after tool execution. |
| `triage_route`   | Written by triage after `classify_request`.       |
| `final_response` | Written by responder after the final response.    |

Keep these keys in sync with `app/agent/google/agents/callbacks.py`,
`app/agent/README.md`, tests, and eval record context.

### Step 4 - Expose Runtime Surfaces

**Files:** `app/agent/google/serve/fastapi_app.py`, `app/agent/google/serve/a2a_app.py`

FastAPI is the traditional HTTP surface:

- `/health`: liveness check with OpsML agent name.
- `/chat`: runs one query through the ADK pipeline.
- `/metrics`: Prometheus metrics.

A2A is the agent-discovery and JSON-RPC surface:

- `/health`: liveness check with OpsML agent name.
- `/.well-known/agent-card.json`: A2A discovery document.
- `/`: JSON-RPC `message/send` endpoint.
- `/metrics`: Prometheus metrics.

The A2A `AgentCard` is built from the OpsML agent spec so skill metadata stays tied
to `app/agent/opsmlspec.yaml`.

### Step 5 - Package, Verify, Deploy

**Files:** `Dockerfile`, `infraspec.yaml`, `mise.toml`

`mise.toml` owns local setup, linting, tests, evals, serving, and smoke checks.
`Dockerfile` builds the image. `infraspec.yaml` owns Harness deployment command,
healthcheck, routing, and environment metadata.

Run `mise run agent:lock` when OpsML service artifacts need to be refreshed after
spec or prompt registration changes.

---

## Current File Reference

| File                                      | Purpose                                                          |
| ----------------------------------------- | ---------------------------------------------------------------- |
| `app/agent/opsmlspec.yaml`                | Service identity, prompt aliases, A2A metadata, deploy metadata. |
| `app/agent/prompts/triage.yaml`           | Triage prompt and workflow eval tasks.                           |
| `app/agent/prompts/responder.yaml`        | Responder prompt and workflow eval tasks.                        |
| `app/agent/shared/setup.py`               | OpsML AppState, typed prompts, Scouter queue, teardown.          |
| `app/agent/shared/scenarios.jsonl`        | Scenario-level eval cases.                                       |
| `app/agent/google/agents/pipeline.py`     | Root `SequentialAgent`, runner factory, one-shot service.        |
| `app/agent/google/agents/triage.py`       | Triage sub-agent, classifier tool, route eval record.            |
| `app/agent/google/agents/responder.py`    | Responder sub-agent, branch tools, final eval record.            |
| `app/agent/google/agents/callbacks.py`    | Shared state and callback helpers.                               |
| `app/agent/google/evaluation/evaluate.py` | Offline Scouter eval orchestrator.                               |
| `app/agent/google/serve/fastapi_app.py`   | FastAPI runtime surface.                                         |
| `app/agent/google/serve/a2a_app.py`       | A2A runtime surface.                                             |
| `.github/skills/espresso-ai/SKILL.md`     | Repo-local agent guidance skill.                                 |
| `mise.toml`                               | Setup, lint, test, eval, serve, and verification tasks.          |

---

## Local Setup And Commands

Set up local development:

```sh
mise trust
mise install
mise run setup.local
```

Serve FastAPI locally without live OpsML/Scouter services:

```sh
mise run serve:google:fastapi:offline
curl http://localhost:8000/health
curl -X POST http://localhost:8000/chat \
  -H 'content-type: application/json' \
  -d '{"query":"My API times out"}'
curl http://localhost:8000/metrics
```

Serve A2A locally without live OpsML/Scouter services:

```sh
mise run serve:google:a2a:offline
curl http://localhost:8000/health
curl http://localhost:8000/.well-known/agent-card.json
```

## Configuration

| Variable                          | Required           | Description                                                   |
| --------------------------------- | ------------------ | ------------------------------------------------------------- |
| `GENAI_GATEWAY_URL`               | Live model calls   | OpenAI-compatible GenAI Studio/Gateway base URL.              |
| `GENAI_API_KEY`                   | Live model calls   | GenAI Studio/Gateway API key.                                 |
| `OPSML_OFFLINE`                   | Local/offline only | Enables OpsML local/offline startup behavior.                 |
| `SCOUTER_OFFLINE`                 | Local/offline only | Uses Scouter mock transport for queues and evals.             |
| `AGENT_HOST`                      | A2A only           | Host advertised in the A2A agent card. Defaults to `0.0.0.0`. |
| `AGENT_PORT`                      | A2A only           | Port advertised in the A2A agent card. Defaults to `8000`.    |
| `UV_INDEX_SHIPT_HARNESS_USERNAME` | Build only         | Harness/Artifactory PyPI username.                            |
| `UV_INDEX_SHIPT_HARNESS_PASSWORD` | Build only         | Harness/Artifactory PyPI password.                            |

Use `OPSML_OFFLINE=1` and `SCOUTER_OFFLINE=1` for deterministic local development,
unit tests, and eval smoke checks.

---

## How To Customize The Agent

For most product changes, update the layers in this order:

1. Update `app/agent/opsmlspec.yaml` for service name, description, A2A skill
   metadata, examples, supported interfaces, deploy URLs, and healthcheck.
2. Update or add prompt YAML under `app/agent/prompts/` for model, prompt text, and
   evaluation tasks.
3. Update `Prompts` in `app/agent/shared/setup.py` so every prompt-card alias is
   loaded from `app.service["<alias>"]`.
4. Implement or update ADK sub-agent modules under `app/agent/google/agents/`.
5. Wire sub-agents into `build_root_agent()` in `app/agent/google/agents/pipeline.py`.
6. Update `app/agent/shared/scenarios.jsonl` for user-facing eval coverage.
7. Run `mise run agent:lock` when service artifacts need to be refreshed.
8. Run relevant verification, usually `mise run test:unit`,
   and the service smoke check for the surface you changed.

Tools are plain Python callables registered on the relevant `LlmAgent`. Keep tool
signatures typed, docstrings concise, and return shapes deterministic.

---

## How To Write Evaluation Tasks

There are two evaluation levels:

- Prompt-level workflow tasks live in `app/agent/prompts/*.yaml`. Use these for
  sub-agent behavior such as tool calls, routes, trajectory, trace spans, and
  intermediate context.
- Scenario-level final-response tasks live in `app/agent/shared/scenarios.jsonl`.
  Use these for end-to-end user-facing outcomes.

Eval task `context_path` values must match fields emitted in Python `EvalRecord`
context. Current workflow records include:

- `triage_evaluation`: `query`, `response`, `tool_call_names`,
  `tool_call_trajectory`, `tool_calls`, `tool_results`, `triage_route`.
- `responder_evaluation`: all triage fields plus `final_response`.

Prefer deterministic `Assertion` or `TraceAssertion` tasks before `LLMJudge`.
Only use an LLM judge when semantic quality cannot be proved with cheaper checks.

Test evaluation changes with:

```sh
mise run lints:opsml
mise run eval:google
```

Also run `mise run test:unit` when Python emitters, callbacks, tools, or scenarios
changed.

---

## Deployment Notes

The Docker build uses the Shipt Harness PyPI index:

```sh
docker build \
  --build-arg UV_INDEX_SHIPT_HARNESS_USERNAME=$HARNESS_AR_PYPI_USER \
  --build-arg UV_INDEX_SHIPT_HARNESS_PASSWORD=$HARNESS_AR_PYPI_PASS \
  -t espresso-ai .
```

`infraspec.yaml` chooses the runtime command. The default runtime surface is FastAPI:

```yaml
command: "uvicorn app.agent.google.serve.fastapi_app:app --host 0.0.0.0 --port 8000 --log-config log_config.json"
healthcheck: /health
```

To deploy A2A, use `app.agent.google.serve.a2a_app:app` instead.

Before production use, replace `TODO-ESPRESSO` values, confirm GenAI credentials,
confirm `mise run agent:lock` runs before image build, and replace ADK
`InMemorySessionService` if the app needs durable conversational state.

---

## Common Mistakes

**Prompt alias drift** - `service.cards[].alias` in `opsmlspec.yaml` must match
`Prompts` fields and `app.service["<alias>"]` lookups in `shared/setup.py`.

**Eval alias drift** - prompt `evaluation.alias` must match the alias passed to
`span.add_queue_item(...)` in the Python eval emitter.

**Context-path drift** - every eval task `context_path` must exist in the emitted
`EvalRecord` context or scenario context.

**State-key drift** - keep `query`, `tool_calls`, `triage_route`, and
`final_response` aligned across callbacks, pipeline docs, tests, and eval context.

**Early shared-config initialization** - callers must choose offline/mock transport
before the first `get_agent_state(...)` call.

**A2A URL drift** - keep advertised host/port, `opsmlspec.yaml` interfaces, and
deployment routing consistent.

**In-memory production sessions** - `InMemorySessionService` is fine for local
development and smoke tests, but durable conversational apps need a backed session
store.
