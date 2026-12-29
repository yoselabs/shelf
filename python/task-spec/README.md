# task-spec

**A task is a specification.** The model, the ports and the linter every task tool shares; they are stdlib only and name no tracker. The command line adds verb-cli.

```python
from task_spec import Task, Trust, Finding, Remedy, TaskStore, AttentionStore

task = Task(id="t-1", title="Add X", why="...", touches=("pkg/x.py",), acceptance=("pytest -> exit 0",), trust=Trust.OWNED)
Finding(task="t-1", repo="shelf", rule="acceptance-checkable", remedy=Remedy.MECHANICAL, why="no command")
```

## Rules

- `Trust` is `proposed` (an agent filed it) or `owned` (the owner wrote or raised it); an engine runs only `owned`.
- A `Finding` carries who can fix it: `owner`, `mechanical` or `agent`.
- `TaskStore` (get, all, save) and `AttentionStore` (ask, pending, resolve) are protocols; a tracker adapter implements them.
  A task ask is an `AskKind` and ends in one typed edit of the task.
- `task_spec.testing` holds in-memory stores and `task_store_contract` / `attention_store_contract`, plain functions that
  raise AssertionError: run them against any adapter.

## The linter and the command

`lint(task, repo, exists)` is a pure function: findings, each with a `rule`, a `remedy` (who can fix it) and a `fix` (what to do).
Rules: `section-missing`, `touches-path-missing`, `machine-local-path`, `decision-quote`, `acceptance-command`, `acceptance-vague`,
`park-label`, `open-questions`, `size`. It cannot tell that a quote is genuine, a criterion meaningful or a number right.

```bash
task-spec lint one <id> [--json]            # one task in this repo; exit 1 on findings, 2 on an unknown id
task-spec lint scan [--all-repos] [--json]  # every task not closed; --all-repos = each main checkout under ~/Workspaces
task-spec template feature|bug              # a body to fill in; filled, it passes `lint one`
task-spec queue [--all-repos] [--json]      # proposed tasks awaiting the owner, with their finding counts
```

`task_spec.bd` is the one module that runs `bd`; `parse_task` reads its JSON into a `Task`.
