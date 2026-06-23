# Google ADK Reference

Espresso's current template is a Google ADK multi-agent pipeline. The root agent is a `SequentialAgent` that runs `triage_agent` first and `responder_agent` second.

## Espresso Files

- `app/agent/google/agents/pipeline.py`: root `SequentialAgent`, runner factory, one-shot CLI service, and fallback response.
- `app/agent/google/agents/triage.py`: classifier tool, triage `LlmAgent`, callback, and eval emitter.
- `app/agent/google/agents/responder.py`: branch tools, responder `LlmAgent`, callback, and eval emitter.
- `app/agent/google/agents/callbacks.py`: shared state keys, tool-call capture, final-text extraction, and tool-result derivation.
- `app/agent/google/serve/fastapi_app.py`: FastAPI lifecycle and `/chat` runner invocation.
- `app/agent/google/serve/a2a_app.py`: A2A `AgentCard` construction and Starlette app.
- `app/agent/google/evaluation/evaluate.py`: ADK runner bridge for Scouter offline evaluation.

## Pipeline Shape

The default flow is:

```text
query -> triage_agent -> responder_agent -> final response
```

`build_root_agent()` creates:

```python
SequentialAgent(
    name="espresso_ai_pipeline",
    sub_agents=[build_triage_agent(), build_responder_agent()],
)
```

Use `build_runner_for(...)` to create the ADK `Runner` and `InMemorySessionService`. FastAPI, A2A, CLI, and eval code should share this construction path.

## Explaining the Repo to a New User

Use this compact explanation:

- `app/agent/opsmlspec.yaml` and `app/agent/prompts/*.yaml` define the agent's identity, prompts, model choices, A2A skill metadata, and evaluation tasks.
- `app/agent/shared/setup.py` loads the OpsML service artifacts and initializes Scouter instrumentation.
- `app/agent/google/agents/triage.py` classifies the request and writes `triage_route`.
- `app/agent/google/agents/responder.py` calls the route-specific tool and writes the final response.
- `app/agent/google/agents/pipeline.py` combines the sub-agents into a `SequentialAgent`.
- `app/agent/google/serve/fastapi_app.py` exposes `/chat`; `app/agent/google/serve/a2a_app.py` exposes A2A discovery and JSON-RPC.
- `app/agent/google/evaluation/evaluate.py` runs the offline eval suite from `app/agent/shared/scenarios.jsonl`.

Avoid explaining every dependency first. Start with the request flow, then map each file to the layer it owns.

## State Keys

Keep these synchronized with `app/agent/google/agents/callbacks.py` and `app/agent/README.md`:

- `query`: set when the ADK session is created.
- `tool_calls`: appended by every sub-agent `after_tool_callback`.
- `triage_route`: written by triage after `classify_request`.
- `final_response`: written by responder after the final response.

If you add a sub-agent or new state key, update callbacks, README contract, tests, and eval record context together.

## LlmAgent Guidance

Build each `LlmAgent` from its OpsML prompt card:

- Use `LiteLlm(model=f"openai/{config.prompts.<name>.prompt.model}")`.
- Use the prompt card message text for `instruction`.
- Keep `description` specific to the sub-agent's role.
- Register only the tools that sub-agent is allowed to call.
- Use `after_tool_callback=capture_tool_call` when tool trajectory matters.
- Use `after_agent_callback` to write state and emit Scouter eval records.

Instructions should define role, tool-use rules, output shape, and what not to do. Avoid broad prompts that let a sub-agent call another sub-agent's tools.

## Tool Guidance

ADK tools are plain Python callables. Keep them as stable business APIs for the model:

- Typed parameters.
- Concise docstrings that describe behavior and return shape.
- Deterministic return dictionaries.
- No hidden network calls in default template tools.
- Clear status fields or stable error shapes when failures are possible.

Test tool functions directly before testing ADK wiring.

## Adding a Custom ADK Sub-Agent

1. Create the prompt card in `app/agent/prompts/<name>.yaml`.
2. Add the card alias to `app/agent/opsmlspec.yaml`.
3. Add a typed field to `Prompts` in `app/agent/shared/setup.py`.
4. Create `app/agent/google/agents/<name>.py` with a `build_<name>_agent()` factory.
5. Add deterministic tools in that module or a nearby module, keeping signatures typed and return dictionaries stable.
6. Add callbacks if the sub-agent must write shared state or emit Scouter eval records.
7. Add the new builder to `build_root_agent()` in `pipeline.py`.
8. Update tests and scenarios for the new route or workflow.

## FastAPI Surface

`fastapi_app.py` owns traditional HTTP usage:

- Lifespan initializes shared OpsML/Scouter config, root agent, runner, and session service.
- `/health` returns status and the OpsML agent name.
- `/chat` creates a session, stores `query` in state, runs ADK, and returns `AgentResponse`.
- `/metrics` is exposed by `prometheus-fastapi-instrumentator`.

Keep route handlers thin: parse input, invoke the runner, translate result to the response model.

## A2A Surface

`a2a_app.py` owns A2A protocol usage:

- Builds the A2A `AgentCard` from the OpsML `AgentSpec`.
- Preserves skill metadata, examples, input modes, output modes, and capabilities.
- Wraps the root ADK agent with `to_a2a(...)`.
- Adds `/health` and `/metrics`.

When changing `opsmlspec.yaml` A2A metadata, verify the discovery endpoint and JSON-RPC request path.

## Testing Guidance

- Unit test tools, callbacks, state updates, fallback behavior, and route handlers with fakes.
- Avoid live LLM calls in default tests.
- Use offline OpsML and Scouter settings for eval/runtime smoke tests.
- Prefer existing tests in `tests/test_google_callbacks_and_tools.py`, `tests/test_google_pipeline.py`, and `tests/test_google_serve_and_eval.py` as patterns.
