<!-- blueprint:begin -->
## Working agreement (managed by blueprint; do not edit between the markers)

Read a file below when its trigger applies, not before.

| file | read when |
|---|---|
| [docs/agents/constitution.md](docs/agents/constitution.md) | before changing anything: what done means, what is never skipped |
| [docs/agents/working-with-agents.md](docs/agents/working-with-agents.md) | at session start and handoff, before a commit or push: loop, rules, survey |
| [docs/agents/gate.md](docs/agents/gate.md) | before you run `just check` or call work done; when a check fails, or you add one or touch hooks |
| [docs/agents/testing.md](docs/agents/testing.md) | before writing or changing any test |
| [docs/agents/architecture.md](docs/agents/architecture.md) | before adding a module, dependency or layer |
| [docs/agents/health.md](docs/agents/health.md) | before planning a bead: the trends that say slicing is failing |
| [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md) | before creating, claiming or closing work (`bd`) |
| [docs/agents/editing.md](docs/agents/editing.md) | before changing more than three sites at once |
| [docs/agents/domain.md](docs/agents/domain.md) | before naming a concept or recording a decision; index: `docs/adr/INDEX.md` |
| [docs/agents/writing-for-agents.md](docs/agents/writing-for-agents.md) | before writing text an agent reads: AGENTS.md, docs/agents, a skill, a prompt, a helper's brief |
{{stack_rows}}

Run `/blueprint` to audit this repo's setup; it changes nothing until the owner says yes.
<!-- blueprint:end -->
