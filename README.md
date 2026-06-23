<div align="center">
  <br>
  <img src="./docs/assets/espresso-ai.png" width="1200" height="600" alt="espresso" />
  <br>

  <p align="center">
  <a href="https://www.python.org/downloads/release/python-3120/">
    <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-62C975?style=for-the-badge&logo=python&logoColor=white" /></a>&nbsp;

  <a href="https://docs.astral.sh/ruff/">
    <img alt="Ruff" src="https://img.shields.io/badge/Linter-Ruff-62C975?style=for-the-badge&logo=ruff&logoColor=white" /></a>&nbsp;

  <a href="https://docs.astral.sh/uv/">
    <img alt="uv" src="https://img.shields.io/badge/Package%20Manager-uv-62C975?style=for-the-badge&logo=uv&logoColor=white" /></a>&nbsp;
  </p>
</div>

---

> [!IMPORTANT]
> After creating a project from this template, search the repo for `TODO-ESPRESSO` and follow the inline instructions before releasing to staging or production.

## Table of Contents

- [What this is](#what-this-is)
- [Before you start](#before-you-start)
- [GenAI Gateway access](#genai-gateway-access)
- [Quickstart](#quickstart)
- [Architecture](#architecture)
- [Project structure](#project-structure)
- [How to customize the agent](#how-to-customize-the-agent)
- [Running locally](#running-locally)
- [Verification workflow](#verification-workflow)
- [Evaluations](#evaluations)
- [Linting and tests](#linting-and-tests)
- [Deployment](#deployment)
- [Configuration](#configuration)
- [Maintainers](#maintainers)

## What This Is

`espresso-ai` is Shipt's template for building AI agent services on the AI
Platform stack. It wires Google ADK to OpsML prompt/agent cards, Scouter/DataDog
tracing and evaluations, FastAPI, A2A, Docker, and Harness deployment.

This branch ships a working multi-agent Google ADK pipeline:

```text
user query
    |
    v
SequentialAgent("espresso_ai_pipeline")
    |-- triage_agent (LlmAgent)
    |      tool: classify_request
    |      emits: triage_evaluation
    |
    `-- responder_agent (LlmAgent)
           tools: plan_weeknight_dinner, debug_api_timeout
           emits: responder_evaluation
    |
    v
final response
```

The included behavior is intentionally small: classify a request as either `dinner` or `timeout`, call the matching domain tool, and produce a concise response. Replace the prompts, tools, and eval scenarios with your product behavior.

For file-by-file architecture notes, see [AGENTS.md](./AGENTS.md) and [app/agent/README.md](./app/agent/README.md).

## Before You Start

You'll need:

- Access to Shipt's Python package registry through Artifactory/Harness.
- A GenAI Studio or GenAI Gateway API key.
- `mise`, `uv`, and Python 3.12 from the project toolchain.

Install `mise` if you do not already have it:

```sh
brew install mise
```

See [workstation setup](https://app.clickup.com/36127442/v/dc/12egpj-437130/12egpj-365204) if you have not configured local development credentials yet. After creating a new project from this template, update every `TODO-ESPRESSO` marker before release.

## GenAI Gateway Access

The ADK agents use LiteLLM with the OpenAI-compatible provider prefix:

```python
LiteLlm(model=prompt_model)
```

That means the runtime credentials should use LiteLLM/OpenAI-compatible environment variables.

For local development and PoC work, use the GenAI Studio passthrough. It exposes an OpenAI-compatible API backed by Shipt-approved models.

1. Go to Settings -> Account -> API Keys in GenAI Studio and create an API key.
2. Set these in your shell, or drop them in a `.env` file at the project root (the repo root, next to `mise.toml`). The app loads that `.env` automatically on startup, so you don't have to export anything yourself:

```sh
GENAI_GATEWAY_URL=https://genai-ai-studio.ml.us-central1.shipt.com/api
GENAI_API_KEY=<your GenAI Studio API key>
```

3. Verify the key directly:

```sh
curl "$GENAI_GATEWAY_URL/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $GENAI_API_KEY" \
  -d '{"model": "google/gemini-2.5-flash", "messages": [{"role": "user", "content": "Hello!"}]}'
```

Access to the staging/production GenAI Gateway is approval-based. Request access through the [internal GenAI Gateway process](https://app.clickup.com/36127442/v/fm/12egpj-1120954) before deploying outside local development.

For full API key setup and usage examples, see the [GenAI Studio programmatic access guide](https://ai-platform-docs.ml.us-central1.staging.shipt.com/genai/studio/programmatic-access/).

## Quickstart

Set up the repo:

```sh
mise trust
mise install
mise run setup:local
```

Run the FastAPI app locally with offline OpsML/Scouter behavior:

```sh
mise run serve:google:fastapi:offline
```

Then, from another terminal:

```sh
curl http://localhost:8000/health
curl -X POST http://localhost:8000/chat \
  -H 'content-type: application/json' \
  -d '{"query":"My API times out"}'
curl http://localhost:8000/metrics
```

Run the A2A surface instead when you need agent-card discovery and JSON-RPC task handling:

```sh
mise run serve:google:a2a:offline
curl http://localhost:8000/health
curl http://localhost:8000/.well-known/agent.json
```

Run the ADK Web UI surface when you want a browser playground, traces, and ADK's REST surface alongside the same agent:

```sh
mise run serve:google:web:offline
# then open http://localhost:8000 in a browser
curl http://localhost:8000/health
curl http://localhost:8000/metrics
```

> [!WARNING]
> **Memory caveat:** The agent uses ADK's default `InMemorySessionService`. In a deployed pod that history grows in process memory until the container is OOM killed. Before staging or production, swap in an external session store (Postgres or another backed store) so history survives restarts and stays bounded. These servers are a starting point. More scaffolding is needed before they are ready for real use cases.

> [!NOTE]
> **ADK Web UI is experimental:** The `adk web` surface is still tagged experimental upstream and is meant for local development. For real use cases you'll need a real frontend. Consider [ag-ui](https://github.com/ag-ui-protocol/ag-ui) or another UI that hits the A2A endpoint directly.

Run the agent as a one-shot CLI when you want to drive a single query without standing up a server (handy for prompt iteration and debugging):

```sh
SCOUTER_OFFLINE=1 uv run python -m app.agent.google "My API times out"
# or
mise run serve:google:cli
```

## Architecture

The application has five layers:

| Step | What                                         | Current files                                                                                                     |
| ---- | -------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| 1    | Declare service, skills, prompts, eval tasks | `app/agent/opsmlspec.yaml`, `app/agent/prompts/*.yaml`                                                            |
| 2    | Load OpsML AppState and prompt cards         | `app/agent/shared/setup.py`                                                                                       |
| 3    | Build the ADK pipeline                       | `app/agent/google/agents/*.py`                                                                                    |
| 4    | Expose runtime surfaces                      | `app/agent/google/serve/fastapi_app.py`, `app/agent/google/serve/a2a_app.py`, `app/agent/google/serve/web_app.py` |
| 5    | Package and deploy                           | `Dockerfile`, `infraspec.yaml`                                                                                    |

The shared setup uses `AppState.from_path(path=app/agent/opsml_service)`. Offline startup is controlled by `OPSML_OFFLINE=1`; Scouter mock transport is controlled separately by `SCOUTER_OFFLINE=1`.

## Project Structure

```text
app/agent/
|-- opsmlspec.yaml
|-- opsml.lock
|-- opsml_service/
|-- prompts/
|   |-- triage.yaml
|   `-- responder.yaml
|-- shared/
|   |-- config.py
|   |-- setup.py
|   |-- __init__.py
|   `-- scenarios.jsonl
`-- google/
    |-- __main__.py
    |-- agents/
    |   |-- callbacks.py
    |   |-- pipeline.py
    |   |-- triage.py
    |   `-- responder.py
    |-- evaluation/
    |   |-- evaluate.py
    |   `-- user_agent.py
    `-- serve/
        |-- fastapi_app.py
        |-- a2a_app.py
        `-- web_app.py
tests/
|-- conftest.py
|-- test_google_callbacks_and_tools.py
|-- test_google_cli.py
|-- test_google_pipeline.py
|-- test_google_serve_and_eval.py
`-- test_google_tool_evaluation_config.py
```

## How To Customize The Agent

Most teams start by changing these files:

| Change                                         | Files                                                                      |
| ---------------------------------------------- | -------------------------------------------------------------------------- |
| Agent identity, A2A skill metadata, deploy URL | `app/agent/opsmlspec.yaml`                                                 |
| Triage behavior and eval tasks                 | `app/agent/prompts/triage.yaml`, `app/agent/google/agents/triage.py`       |
| Response behavior and eval tasks               | `app/agent/prompts/responder.yaml`, `app/agent/google/agents/responder.py` |
| Golden eval scenarios                          | `app/agent/shared/scenarios.jsonl`                                         |
| HTTP API shape                                 | `app/agent/google/serve/fastapi_app.py`                                    |
| Deployment command/resources                   | `infraspec.yaml`, `Dockerfile`                                             |

To add another sub-agent:

1. Create `app/agent/prompts/<name>.yaml` with model, system prompt, and eval tasks.
2. Register it under `service.cards` in `app/agent/opsmlspec.yaml`.
3. Add a field to `Prompts` in `app/agent/shared/setup.py`.
4. Implement `app/agent/google/agents/<name>.py`.
5. Add it to `build_root_agent()` in `app/agent/google/agents/pipeline.py`.

## Running Locally

`mise.toml` owns local mode switching.

| Mode                  | Env vars                               | Purpose                                                                                      |
| --------------------- | -------------------------------------- | -------------------------------------------------------------------------------------------- |
| Offline local         | `OPSML_OFFLINE=1`, `SCOUTER_OFFLINE=1` | Load AppState locally and keep Scouter traffic in-process.                                   |
| Production-like local | no offline vars                        | Use default Scouter transport and the checked-in `opsml_service` artifacts.                  |
| Test/runtime defaults | `OPSML_TESTING=1`                      | Use local endpoint defaults from pyshipt-opsml; does not imply offline service registration. |

Useful user-facing tasks:

```sh
mise run lints:ci
mise run test:unit

# expose the agent via http, a2a, or adk web
mise run serve:google:fastapi:offline
mise run serve:google:a2a:offline
mise run serve:google:web:offline
```

## Evaluations

Run the offline eval suite:

```sh
mise run eval.google
```

The eval runner loads `app/agent/shared/scenarios.jsonl`, drives the ADK `SequentialAgent`, and uses `SimulatedUserAgent` for follow-up turns. Eval records are emitted per sub-agent:

- `triage_evaluation`
- `responder_evaluation`

Prompt-level tasks live next to the prompt cards in `app/agent/prompts/*.yaml`. The responder owns the full tool-trajectory assertion because it observes both the classifier tool and the routed branch tool.

## Linting And Tests

```sh
mise run format
mise run lints:ci
mise run test:unit
```

The unit suite uses `MockConfig` and does not require live OpsML or Scouter services. Coverage is configured in `pyproject.toml` with a 75 percent minimum.

## Deployment

### Docker

The Docker build uses the Shipt Harness PyPI index. Make sure these build args are available in CI or your local shell when building manually:

```sh
docker build \
  --build-arg UV_INDEX_SHIPT_HARNESS_USERNAME=$HARNESS_AR_PYPI_USER \
  --build-arg UV_INDEX_SHIPT_HARNESS_PASSWORD=$HARNESS_AR_PYPI_PASS \
  -t espresso-ai .
```

The Dockerfile intentionally does not set `CMD` or `ENTRYPOINT`. The deployment command comes from `infraspec.yaml`.

### Kubernetes / Harness

Staging and production are disabled by default in `infraspec.yaml`. Before enabling them:

- Replace `TODO-ESPRESSO` values.
- Set the correct owning team and route/subdomain.
- Confirm the FastAPI vs A2A command you want to deploy.
- Confirm GenAI Gateway credentials are available to the runtime.
- Confirm Drone runs `mise run agent:lock` before building staging and production images.
- Replace `InMemorySessionService` before using this as a durable conversational app.

`AppState` loads from `app/agent/opsml_service` with `AppState.from_path(...)`, so CI must refresh the locked OpsML service artifacts before deployment. The Drone staging and production deploy paths run:

```sh
mise run agent.lock
```

That wraps `pyshipt_opsml lock --path app/agent/opsmlspec.yaml`, which registers the agent from `opsmlspec.yaml`, updates `app/agent/opsml.lock`, and downloads the service artifacts consumed at runtime.

The default deployment command is the FastAPI surface:

```yaml
command: "uvicorn app.agent.google.serve.fastapi_app:app --host 0.0.0.0 --port 8000 --log-config log_config.json"
healthcheck: /health
```

To deploy A2A instead, swap the module to `app.agent.google.serve.a2a_app:app`. To deploy the ADK Web UI surface, swap to `app.agent.google.serve.web_app:app`. The Web UI is experimental and should only be enabled after the memory and frontend caveats above are addressed.

## Configuration

## Configuration

| Variable                          | Required           | Description                                                   |
| --------------------------------- | ------------------ | ------------------------------------------------------------- |
| `GENAI_GATEWAY_URL`               | Live model calls   | OpenAI-compatible GenAI Studio/Gateway base URL.              |
| `GENAI_API_KEY`                   | Live model calls   | GenAI Studio/Gateway API key.                                 |
| `OPSML_OFFLINE`                   | Local/offline only | Enables OpsML local/offline startup behavior.                 |
| `SCOUTER_OFFLINE`                 | Local/offline only | Uses Scouter mock transport for queues and evals.             |
| `AGENT_HOST`                      | A2A and Web UI     | Host advertised in the A2A agent card. Defaults to `0.0.0.0`. |
| `AGENT_PORT`                      | A2A and Web UI     | Port advertised in the A2A agent card. Defaults to `8000`.    |
| `UV_INDEX_SHIPT_HARNESS_USERNAME` | Build only         | Harness/Artifactory PyPI username.                            |
| `UV_INDEX_SHIPT_HARNESS_PASSWORD` | Build only         | Harness/Artifactory PyPI password.                            |

## Production Notes

The template uses ADK `InMemorySessionService`. That is fine for local development and smoke tests, but production conversational apps should use a backed session store so history does not disappear on pod restart or grow unbounded in memory.

Streaming is disabled in `opsmlspec.yaml`. Auth on `/chat`, persistent session storage, and user-facing UI are intentionally left for the owning team to implement.

---

<div align="center">
  <sub>Replace all TODO-ESPRESSO tags before release.</sub>
</div>
