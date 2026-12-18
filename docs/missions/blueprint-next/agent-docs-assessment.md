# Do the rendered agent docs earn their place? (bead shelf-nbmm.96)

Assessed 2026-12-18 on the shelf's own render: 10 files, 645 lines, 40 KB, under `docs/agents/`, plus the managed block in AGENTS.md.
Source: `packages/any-knowledge/src/any_knowledge/templates/agents/*.md` (18 templates; the stack ones, unity, dotnet, godot, mcp, nix, compose,
shell, are not rendered here and are not assessed). Real consumers: a2kay, homelab, lifesim, ogy, shelf; the other `shelf-*` folders on this
machine are shelf worktrees.

## Method and its limit

Each line of each file was sorted into one of four kinds:

| kind | test | fate |
|---|---|---|
| derivable | the same fact is in a file the agent reads anyway (justfile, pyproject, `just --list`, `bd prime` hook output, `--help`, the failing row's remedy) | delete |
| enforced | a tool fails the gate when the rule breaks, and the failure names the fix | delete the prose; the failure teaches |
| blueprint-authoring | only matters while editing blueprint config or the justfile | move out of the always-rendered set |
| behaviour | no tool catches it and an agent would plausibly do the wrong thing without it | keep |

Limit: no run of an agent with and without a file was made. "Behaviour" below is a named, plausible action, not a measured one.
Measuring it is the one open item (see Next).

## Verdicts

| file | lines | verdict | to | evidence | the behaviour it changes (keeps only) |
|---|---|---|---|---|---|
| gate.md | 183 | **shrink** | ~30 | 6 of 10 sections are blueprint-authoring or runner internals: modules, step inputs, generated files, one box, watching a running gate, hooks table. Each is also stated by the row or `gate-runner --help` that enforces it. "Tool versions" repeats `.config/mise.toml`. | "Never bypass" table (no `--no-verify`, no weakened test, "fails on main too" is not done, bare `just check`, slow → background); clone setup order; "no CI: `just check` before every push"; exception needs reason + expiry |
| testing.md | 64 | **shrink** | ~35 | "Slow tests" table (13 lines) is derivable from `pyproject.toml` marks and `just --list`. "Where a test goes" duplicates the principles. | scenario first, extend a file not add one, hermetic, no sleep for sync, regression test is a scenario with the bead id |
| python.md | 77 | **shrink** | ~20 | "Tools per role" (16 lines), "Run" (8), "Versions" (8) restate pyproject, justfile and mise. Strict pyrefly and ruff already fail unannotated code and inline `noqa`. | `pathlib`, comments say why, no `print` in library code, injected dependencies, `--help` on every command (ADR 0025), the five traps |
| constitution.md | 49 | **shrink** | ~30 | Articles 1 and 3 restate the AGENTS.md block's done and no-bypass lines. Article 5 repeats domain.md. "Changing this file" is for the shelf, not a consumer. | slice by feature (12), core changes need a reason (13), reversible → decide and write `Assumption:` (9), the ask-the-owner table |
| architecture.md | 34 | **shrink** | ~15 | Its first section says "read the map there, never restated here": a pointer. The rules are what import-linter enforces. | the "where code goes" table (placement: nothing fails if a rule lands in the surface layer); "a forbidden edge is a design change → ask" |
| domain.md | 37 | **shrink** | ~25 | The glossary and ADR index are files the agent opens anyway. The Matt Pocock section is a conflict rule for one skill set. | one name per concept from CONTEXT.md; ADR rewrite, never a second ADR for one topic; "draft as proposed, ask before accepted" |
| editing.md | 12 | **keep** | 12 | Already minimal. | `ast-grep` preview before apply, a script with an asserted count for per-site edits, never `sed -i` |
| health.md | 16 | **delete from the default set** | 0 | Its own text: the task-loop dashboard computes these weekly, "never by hand". A repo without a task-loop profile gets 16 lines no agent can act on. | none for an agent; the planner reads it only where `.task-loop.json` exists |
| issue-tracker.md | 60 | **shrink** | ~25 | The operations table is `bd --help` and the `bd prime` SessionStart hook, which already injects the workflow. | the config traps (worktree database, `bd config set` reverted by checkout, acceptance criteria before open), "not ready" three kinds, never edit `issues.jsonl` |
| working-with-agents.md | 74 | **shrink** | ~40 | "Session loop" repeats the block. "After a blueprint run" (the survey, 8 lines) is one session in the life of a repo, not every session. | worktree per agent, delivery scope (one yes covers one request, grant quoted back), "a rule blocks the task → stop and ask", report names what was run |
| writing-for-agents.md | 29 | **keep** | 29 | Read only when writing agent text (its trigger). Cost is zero otherwise. | the form rules for AGENTS.md and briefs |
| AGENTS.md managed block | ~20 | **keep, shrink the table** | ~14 | The three rule lines are the behaviour. The trigger table lists all 11 files; after the cuts it lists 8 and each trigger must stay true. | bare `just check`, no `--no-verify`, commit only on the owner's yes, read a file when its trigger fires |

Total: 645 → about 290 lines (-55%). Not yet written: this is the plan the owner approves.

## What breaks if the cut is made

Rows (each is named in the doc section in the middle column; not checked: whether the row's own remedy text points at that section. If it does, the fact moves into the remedy before the section goes):

| row | cites | action |
|---|---|---|
| `gate.module-snippets`, `gate.step-inputs`, `gate.just-script`, `gate.just-arg`, `gate.no-ci` | the gate.md sections being removed | the remedy line carries the one fact needed |
| `agents.worktrees`, `agents.worktrees-in-sync` | working-with-agents.md "Worktrees" | kept (the section stays) |
| `backlog.worktree-database` | issue-tracker.md "Config traps" | kept |
| `stack.python-uv.cli-help-tested` | python.md "Code rules" | kept |
| `agents.instructions` | none (reads AGENTS.md, CLAUDE.md) | no change |

Code and tests:

| what | change |
|---|---|
| `any_knowledge/templates/agents/*.md`, 9 files | rewritten shorter; their `{{...}}` placeholders and per-file literals that a test matches stay (writing-for-agents: "keep every literal an agent or a test matches on") |
| `agent-docs.toml` | `health` leaves `required` and moves to `retired` only if no consumer keeps it; otherwise it becomes conditional on a task-loop profile (needs a rule in `agents_block.py`) |
| `packages/blueprint/tests/test_agents_block.py`, `test_agents_docs*.py`, `test_new_stacks.py`, `test_node_tooling.py`, `test_upgrade_convergence.py`, `any-knowledge/tests/test_knowledge.py` | assert the block table and the file set; update to the new set |
| `agents_docs.py`, `agents_block.py`, `upgrade_steps.py` | no logic change except the conditional `health` |
| 5 consumers (a2kay, homelab, lifesim, ogy, shelf) | one `blueprint upgrade` rewrites their files; a consumer that hand-links `docs/agents/health.md` loses the link (grep each before the release) |

## Judgement

- ❌ Keep as is: 645 lines is ~10k tokens of text, most of it facts the agent re-derives from `just --list`, `bd prime`, `--help` or a failing row.
- ❌ Delete all: the "never bypass", delivery-scope, worktree and "ask the owner" rules are the ones no tool enforces and the ones whose breach costs a rollback. They stay.
- ✅ Shrink to the behaviour column, move blueprint-authoring text to the blueprint skill (read when editing blueprint config), delete `health.md` from the default set.

## Next (owner's call, not started)

1. Measure: run one task twice (full docs vs. the shrunk set) and compare the bypass and scope mistakes. Without it the "behaviour" column is a judgement.
2. If approved without the measurement: one bead per template group (gate; testing + python; constitution + architecture + domain; issue-tracker + working-with-agents; health), then one release.
