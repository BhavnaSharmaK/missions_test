# Agent Package

`app/agent/` contains the OpsML spec, prompt cards, shared setup, Google ADK pipeline, eval runner, and deploy surfaces for the template.

## Layout

```text
agent/
|-- opsmlspec.yaml
|-- opsml.lock
|-- prompts/
|   |-- triage.yaml
|   `-- responder.yaml
|-- shared/
|   |-- setup.py
|   |-- __init__.py
|   `-- scenarios.jsonl
`-- google/
    |-- __main__.py
    |-- agents/
    |   |-- __init__.py
    |   |-- callbacks.py
    |   |-- triage.py
    |   |-- responder.py
    |   `-- pipeline.py
    |-- evaluation/
    |   |-- user_agent.py
    |   `-- evaluate.py
    `-- serve/
        |-- fastapi_app.py
        `-- a2a_app.py
```

## Sequential Flow

```text
query -> triage_agent -> responder_agent -> final response
```

`triage_agent` calls `classify_request` exactly once and stores `temp:triage_route`. `responder_agent` reads that route, calls either `plan_weeknight_dinner` or `debug_api_timeout`, and writes the final answer.

Each sub-agent is an `LlmAgent` wired with `output_key` so its response text lands in session state, and `disallow_transfer_to_parent=True` / `disallow_transfer_to_peers=True` so it stays inside the `SequentialAgent` pipeline. `after_tool_callback=capture_tool_call` appends every tool invocation to state, and `after_agent_callback` emits one Scouter eval record via `span.attach_eval(...)`.

## State Keys

All keys live under the `temp:` namespace so ADK clears them between sessions.

`temp:query`: Set when the ADK session is created.

`temp:tool_calls`: Appended by every sub-agent after tool execution.

`temp:triage_route`: Written by triage after `classify_request`.

`temp:triage_response`: Triage agent's `output_key`; captures the model's response text.

`temp:final_response`: Responder agent's `output_key`; the final answer.

Keep these keys in sync with `app/agent/google/agents/callbacks.py`.

## Eval Contract

Both sub-agents publish their eval via `span.attach_eval(...)` inside `attach_agent_eval` (see `callbacks.py`). Records are tagged `source=google_adk` and `agent=<sub_agent_name>`.

Triage context: `query`, `response`, `tool_call_names`, `tool_call_trajectory`, `tool_calls`, `triage_route`.

Responder context: the same fields plus `final_response`. The responder owns the full trajectory assertion because it runs after both the classifier and branch tool.

## Adding a Third Sub-Agent

Add a prompt card under `prompts/`, register it in `opsmlspec.yaml`, add a field to `Prompts` in `shared/setup.py`, implement a new module under `google/agents/`, and append it to the `sub_agents` list in `google/agents/pipeline.py`.
