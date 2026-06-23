# Verification Reference

Use repository-defined commands from `mise.toml`. Prefer these over ad hoc invocations so local and CI behavior stay aligned.

## Setup

```sh
mise trust
mise install
mise run setup:local
```

`setup.local` runs `uv sync --all-extras --group dev`.

## Formatting and Static Checks

```sh
mise run format
mise run lints:ruff
mise run lints:ty
mise run lints:dockerfile
mise run lints:opsml
mise run lints:ci
```

Use `mise run lints:opsml` after changing `app/agent/opsmlspec.yaml`, prompt-card registration, generated OpsML artifacts, or examples that should reflect validated OpsML behavior.

## Tests

```sh
mise run test:unit
mise run test:integration
```

`mise run test:unit` sets `OPSML_OFFLINE=1` and `SCOUTER_OFFLINE=1`, ignores `tests/integration`, and collects coverage for `app`.

## Eval and Runtime Checks

```sh
mise run eval:google
```

## Testing Evaluation Changes

When a user asks "how do I test my evaluations?", use this sequence:

1. Validate OpsML prompt/eval shape:

```sh
mise run lints:opsml
```

2. Run the offline eval orchestrator:

```sh
mise run eval:google
```

3. Run unit tests when Python emitters, callbacks, tools, or scenarios changed:

```sh
mise run test:unit
```

Read failures by checking three things first: the task `context_path`, the emitted `EvalRecord` context, and whether the alias in prompt YAML matches the alias passed to `span.add_queue_item(...)`.

## Local Serving

FastAPI surface:

```sh
mise run serve:google:fastapi:offline
curl http://localhost:8000/health
curl -X POST http://localhost:8000/chat \
  -H 'content-type: application/json' \
  -d '{"query":"My API times out"}'
curl http://localhost:8000/metrics
```

A2A surface:

```sh
mise run serve:google:a2a:offline
curl http://localhost:8000/health
curl http://localhost:8000/.well-known/agent-card.json
```

## Offline Environment

Use these for deterministic local verification:

```sh
OPSML_OFFLINE=1
SCOUTER_OFFLINE=1
```

The repo's offline tasks set these automatically where needed.

## Command Selection

- OpsML spec or prompt-card wiring changes: run `mise run lints:opsml` and usually `mise run agent:lock`.
- Agent behavior changes: run `mise run test:unit`.
- Release readiness: run `mise run lints.ci` and `mise run test:unit`.

## Common Blockers

- Missing Shipt private package registry credentials for `uv sync`.
- `mise trust` has not been run for the repo.
- Existing service already listening on port `8000`.
- Live GenAI credentials unavailable. Prefer offline verification for default tests.
