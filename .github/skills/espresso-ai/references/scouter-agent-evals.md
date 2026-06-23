# Scouter Agent Evaluation Reference

Scouter evaluates agent quality before deploy and during production monitoring. Espresso uses Scouter through OpsML prompt-card evaluation blocks, OpenTelemetry spans, and `EvalRecord`s emitted from ADK callbacks.

## Espresso Files

- `app/agent/prompts/triage.yaml`: `triage_evaluation` alias and tasks for classifier/tool-route behavior.
- `app/agent/prompts/responder.yaml`: `responder_evaluation` alias and tasks for final-response and branch-tool behavior.
- `app/agent/google/agents/triage.py`: emits `EvalRecord` under `TRIAGE_EVAL_ALIAS`.
- `app/agent/google/agents/responder.py`: emits `EvalRecord` under `RESPONDER_EVAL_ALIAS`.
- `app/agent/google/agents/callbacks.py`: captures tool calls and derives eval context.
- `app/agent/shared/scenarios.jsonl`: scenario-level eval cases.
- `app/agent/google/evaluation/evaluate.py`: offline evaluation runner.

## Evaluation Model

Scouter has two complementary views:

- Scenario evaluation checks the final agent response for a test case. Espresso scenario tasks live in `app/agent/shared/scenarios.jsonl`.
- Workflow evaluation checks structured records emitted by sub-agents. Espresso workflow tasks live in each prompt YAML under `evaluation.tasks`.

A scenario can pass while workflow tasks fail. Treat that as a real risk because the final answer may be masking broken routing, missing tool calls, latency issues, or trace problems.

## Eval Aliases

An `AgentEvalProfile` alias must match the alias used when queueing records. In Espresso:

- `triage.yaml` uses `evaluation.alias: triage_evaluation`.
- `triage.py` emits `span.add_queue_item(TRIAGE_EVAL_ALIAS, EvalRecord(...))`.
- `responder.yaml` uses `evaluation.alias: responder_evaluation`.
- `responder.py` emits `span.add_queue_item(RESPONDER_EVAL_ALIAS, EvalRecord(...))`.

When changing an alias, update both the prompt YAML and Python emitter.

## Eval Context Contract

`triage_evaluation` records include:

- `query`
- `response`
- `tool_call_names`
- `tool_call_trajectory`
- `tool_calls`
- `tool_results`
- `triage_route`

`responder_evaluation` records include those same fields plus:

- `final_response`

The responder owns the full trajectory assertion because it runs after both the classifier and branch tool.

## Task Types

Use the cheapest task that proves the behavior:

- `AssertionTask`: deterministic checks on context values, such as route, response type, required fields, or tool-call names.
- `AgentAssertionTask`: deterministic agent-specific checks such as tool calls, arguments, token counts, and response content when available.
- `TraceAssertionTask`: span properties such as span count, order, latency budget, retry count, or trace duration.
- `LLMJudgeTask`: semantic quality checks that require model judgment. Use after deterministic gates when possible because it adds cost and latency.

Tasks can use `depends_on` and conditional gates. Put cheap deterministic checks before LLM judges.

## Writing a New Evaluation Task

Use this decision path:

1. Decide the evaluation level:
   - Workflow task: add it under `evaluation.tasks` in the relevant prompt YAML when validating sub-agent internals, tool calls, route selection, trace spans, latency, or intermediate context.
   - Scenario task: add it to `app/agent/shared/scenarios.jsonl` when validating the final user-facing response for a scenario.
2. Identify the context field:
   - Use existing emitted fields such as `tool_call_names`, `tool_call_trajectory`, `triage_route`, `response`, `final_response`, or `tool_results`.
   - If the field does not exist, update the relevant eval emitter in `triage.py` or `responder.py` and add a focused test.
3. Pick the task type:
   - Use `Assertion` for exact values, strings, arrays, regex, and thresholds.
   - Use `TraceAssertion` for span count, trace duration, and span-level behavior.
   - Use `LLMJudge` only for semantic quality that deterministic assertions cannot prove.
4. Give the task a stable, lowercase-ish `id` and a short `description`.
5. Add `depends_on` when a downstream task assumes a cheaper prerequisite passed.

Example workflow task shape:

```yaml
- task_type: Assertion
  id: branch_tool_called
  context_path: tool_call_names
  operator: ContainsAny
  expected_value: ["plan_weeknight_dinner", "debug_api_timeout"]
  description: Validate that the responder invoked one branch tool.
```

Example scenario task shape:

```json
{
  "task_type": "Assertion",
  "id": "final_response_is_string",
  "context_path": "response",
  "operator": "IsString",
  "expected_value": true
}
```

## Scenario Files

Update `app/agent/shared/scenarios.jsonl` when:

- Prompt behavior changes meaningfully.
- A new route, tool, or sub-agent is added.
- Expected outcome, user persona, or multi-turn behavior changes.
- A bug fix needs a regression scenario.

Use stable `id` values for regression tracking. JSONL is preferred for appendable scenario suites.

## Offline Verification

For deterministic local runs:

```sh
mise run eval:google
```

For a newly added task, run at least:

```sh
mise run lints:ci
```

If the task depends on Python emitter changes, also run:

```sh
mise run test:unit
```

Default tests should not depend on live OpsML, Scouter, or LLM availability. Use `MockConfig()` and offline environment variables for local and CI verification.

## Common Failure Modes

- Prompt YAML alias does not match Python `span.add_queue_item(...)` alias.
- Task `context_path` references a field not emitted in the `EvalRecord`.
- Tool-call trajectory assertions are updated without updating callbacks or state keys.
- Scenario tasks validate final response only while workflow records are broken.
- LLM judge tasks run without cheap prerequisite gates.
