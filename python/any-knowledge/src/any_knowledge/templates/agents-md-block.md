<!-- blueprint:begin -->
## Working agreement (managed by blueprint; do not edit between the markers)

Done = the bead's scenarios green and `just check` green. Never `--no-verify`. Code commit/push only on the owner's yes.
Hand over a branch only with `just preflight` green (includes arch); forbidden to run it → report `preflight not run: <reason>` for the coordinator to run green before accepting.
Task sync is always allowed, including under "don't push"; keep auto-push enabled.
Gate: `just check`, bare (no `|`, `>`). Run before `git push`; the hook then skips. One run per tree: never again on an unchanged tree. `just preflight` (about a minute) after writing the first implementation file and again before reporting: the quick steps and the whole-repo rules the gate shows last. Slow → background. Red → read its log, don't re-run. While fixing a red step, rerun only it with `just <step>`, then the whole preflight once at the end; otherwise never run parts alone. Verify with the repo's `just` recipes, never the tools raw (`uv run ruff`, `pyrefly`, `pytest`): a raw call skips the gate's receipts and its flags drift from the gate's.
Search with `rg`, never `grep` or `find`. No `head` or `tail` on gate or test output without need.
{{dev_line}}
Read a file below when its trigger applies, not before.

| file | read when |
|---|---|
| [docs/agents/constitution.md](docs/agents/constitution.md) | before changing anything: how work is done here |
| [docs/agents/working-with-agents.md](docs/agents/working-with-agents.md) | at session start and handoff: loop, rules, survey |
| [docs/agents/gate.md](docs/agents/gate.md) | when a check fails, or you add one or touch hooks |
| [docs/agents/testing.md](docs/agents/testing.md) | before writing or changing any test |
| [docs/agents/architecture.md](docs/agents/architecture.md) | before adding a module, dependency or layer |
| [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md) | before creating, claiming or closing work (`bd`) |
| [docs/agents/editing.md](docs/agents/editing.md) | before changing more than three sites at once |
| [docs/agents/domain.md](docs/agents/domain.md) | before naming a concept or recording a decision; index: `docs/adr/INDEX.md` |
| [docs/agents/agent-briefs.md](docs/agents/agent-briefs.md) | before briefing an in-session coding agent, and before merging its branch |
| [docs/agents/writing-for-agents.md](docs/agents/writing-for-agents.md) | before writing text an agent reads: AGENTS.md, docs/agents, a skill, a prompt, a helper's brief |
{{stack_rows}}

Run `/blueprint` to audit this repo's setup; it changes nothing until the owner says yes.
<!-- blueprint:end -->
