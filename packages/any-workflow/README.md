# any-workflow

**Stop letting a workflow be whatever the agent remembers of a prompt.** A workflow is a file: nodes, what each may decide, what
runs it, what it waits for, how often a failure may send it back. It is read strictly (an unknown key is an error that names it) and
compiled to a plan with a digest a run can pin itself to.

Default view: `compile_plan(load(text))` gives the ordered `Plan`; `plan.render()` is the dry run.
Opt-ins: `Retry` (a bounded back-edge to an earlier node), `foreach` over an earlier node's output, `final` nodes that always run.

```python
from any_workflow import compile_plan, load

plan = compile_plan(load(Path(".factory/workflows/default.yaml").read_text()))
print(plan.render())   # 1. triage [agent/prompt]  2. implement ...  3. checks [gate/shell] (on failure back to implement, at most 3 more)
plan.digest            # identity of the file's exact text: record it with the run, read the file at that commit to replay
```

File (`schema: factory.workflow/2`): `name`, `version`, `defaults` (`model`, `budget_usd`, `timeout_s`, `max_attempts`), `requires`
(exact pins `==x.y.z` for `tools` and `skills`), `nodes`. A node has `id`, `kind` (`agent` | `tool` | `gate` | `ask`), `exec`
(`agent`: `prompt` or `skill`; `tool`/`gate`: `shell` (an `argv` list) or `python` (`module:function`); `ask`: none), `depends_on`,
`when`, `foreach` (`<node>.<field>`, from a node in `depends_on`), `out`, `role`, `model`, `timeout_s`, `final`, and
`retry: {max, goto, feedback: capped|full|none, stop_if_same}`. `goto` must be a node this one depends on. Cycles are refused.

This package only reads and plans; running a plan (executors, journal, asks) belongs to the runner that calls it.
