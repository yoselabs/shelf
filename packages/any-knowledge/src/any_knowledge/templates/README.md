# Culture templates

Files `blueprint gate render` renders into a consumer repo, whole, on every run; `render --check` fails on drift. `{{name}}` takes its
value from `[agents]` in the repo's `.config/blueprint.toml`; everything else is fixed text. Edit here, never in a consumer's copy:
a repo's own rules go in its AGENTS.md, outside the blueprint markers.

| template | target in the consumer | required |
|---|---|---|
| `agents/constitution.md` | `docs/agents/constitution.md` | always |
| `agents/working-with-agents.md` | `docs/agents/working-with-agents.md` | always |
| `agents/gate.md` | `docs/agents/gate.md` | always |
| `agents/testing.md` | `docs/agents/testing.md` | always (fill `scenario_dir`, `unit_dir`, `architecture_dir`) |
| `agents/architecture.md` | `docs/agents/architecture.md` | always (fill `layer_config`) |
| `agents/health.md` | `docs/agents/health.md` | always (fill `hot_files`, `core`) |
| `agents/issue-tracker.md` | `docs/agents/issue-tracker.md` | always while the tracker is beads |
| `agents/editing.md` | `docs/agents/editing.md` | always |
| `agents/domain.md` | `docs/agents/domain.md` | always |
| `agents/python.md` | `docs/agents/python.md` | per stack: python-uv (fill `<role>_tool` and `<role>_run` for each role in the table, `inner_loop`, `scenario_dir`, `glossary_file`) |
| `agents/dotnet.md` | `docs/agents/dotnet.md` | per stack: dotnet |
| `agents/godot.md` | `docs/agents/godot.md` | per framework: godot (fill `godot_root`) |
| `agents/mcp.md` | `docs/agents/mcp.md` | per framework: mcp (fill `mcp_root`) |
| `agents-md-block.md` | the managed block in `AGENTS.md`, between its markers | always (fill `stack_rows`: one table row per stack or framework file present) |

## Writing a template

Readers are agents, every token is paid on every read. Model line (the gate rule in `agents-md-block.md`):

> Gate: `just check`, bare (no `|`, `>`). Run before `git push`; the hook then skips. Slow → background. Red → read its log, don't re-run. Never run parts alone.

- Command, then rules as fragments: `Slow → background`, `no \`|\``. No connective prose.
- Rules, not reasons. A reason stays only when an agent would argue the rule away without it.
- Symbols an agent already reads: `→`, `|`, `>`, `✅`/`❌`. No invented abbreviations.
- Stack-neutral unless the file is per stack (`just check`, never `uv run just check`).
- No history, dates or incident stories; those go in ADRs.

## Filling `python.md`

The file states no tool of its own: every cell in the tools-per-role table is the repo's. Fill the
tool and the command from what the repo has, not from the shelf's choices: the `stack.python-uv.<role>`
rows of `blueprint check --concern stack` print the detected tool per role, and the justfile names
what runs it. A role the repo has no tool for says `none yet` (and the reason), never another repo's tool.
`inner_loop` is the command a contributor runs while iterating (a fast test target); delete the line
when the repo has none. `glossary_file` is where the repo keeps its domain terms.
