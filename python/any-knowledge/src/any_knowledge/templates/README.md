# Culture templates

Files `blueprint gate render` renders into a consumer repo, whole, on every run; `render --check` fails on drift. `{{name}}` takes its
value from `[agents]` in the repo's `.config/blueprint.toml`; everything else is fixed text. Edit here, never in a consumer's copy:
a repo's own rules go in its AGENTS.md, outside the blueprint markers.

| template | target in the consumer | required |
|---|---|---|
| `agents/constitution.md` | `docs/agents/constitution.md` | always |
| `agents/working-with-agents.md` | `docs/agents/working-with-agents.md` | always |
| `agents/agent-briefs.md` | `docs/agents/agent-briefs.md` | always |
| `agents/gate.md` | `docs/agents/gate.md` | always |
| `agents/testing.md` | `docs/agents/testing.md` | always (fill `scenario_dir`, `unit_dir`, `architecture_dir`) |
| `agents/architecture.md` | `docs/agents/architecture.md` | always (fill `layer_config`) |
| `agents/issue-tracker.md` | `docs/agents/issue-tracker.md` | always while the tracker is beads |
| `agents/editing.md` | `docs/agents/editing.md` | always |
| `agents/domain.md` | `docs/agents/domain.md` | always |
| `agents/python.md` | `docs/agents/python.md` | per stack: python-uv (fill `<role>_tool` and `<role>_run` for each role in the table, `inner_loop`, `scenario_dir`, `glossary_file`) |
| `agents/dotnet.md` | `docs/agents/dotnet.md` | per stack: dotnet |
| `agents/godot.md` | `docs/agents/godot.md` | per framework: godot (fill `godot_root`) |
| `agents/mcp.md` | `docs/agents/mcp.md` | per framework: mcp (fill `mcp_root`) |
| `agents-md-block.md` | the managed block in `AGENTS.md`, between its markers | always (fill `stack_rows`: one table row per stack or framework file present; `dev_line`: the run-the-app line when the repo declares `.config/dev.toml`, else nothing) |

## Writing a template

Follow [agents/writing-for-agents.md](agents/writing-for-agents.md): it is the method for every text an agent reads, these
templates included.

## Repo-specific decision stores and commands

Optional `[agents]` values: `decision_dir` (default `docs/adr`), `decision_index_command`
(default `uv run python -m any_knowledge index --write`), `render_command` (default `uv run blueprint gate render`).
Commands run from the repo root: a workspace with Python under `python/` sets the latter two to
`uv run --project python python -m any_knowledge index --write` and `uv run --project python blueprint gate render`.
A different decision store sets both its directory and its own index command; the override changes docs, not the indexer's storage format.

## Filling `python.md`

The file states no tool of its own: every cell in the tools-per-role table is the repo's. Fill the
tool and the command from what the repo has, not from the shelf's choices: the `stack.python-uv.<role>`
rows of `blueprint check --concern stack` print the detected tool per role, and the justfile names
what runs it. A role the repo has no tool for says `none yet` (and the reason), never another repo's tool.
`inner_loop` is the command a contributor runs while iterating (a fast test target); delete the line
when the repo has none. `glossary_file` is where the repo keeps its domain terms.
