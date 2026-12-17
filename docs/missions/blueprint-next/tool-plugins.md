# Tools as plugins: one place per tool

Status: proposal, 2026-12-17. Owner direction (session, 2026-12-17): every tool blueprint connects encapsulates everything about itself; which stack it belongs to is the tool's own statement; a composition root interconnects tools per folder and stack. Today's plugins (`plugins/*.toml`) group rows by concern; this adds the missing unit underneath: the tool.

## The problem, measured

A tool's facts are spread over many files, so a change to one tool is a change in many places, and a missing place is a silent gap.

| tool | files in `packages/blueprint/src` that name it |
|---|---|
| biome | 8: `profiles/node.toml`, `banned_tools.toml`, `hidden_files.py`, `one_config.py`, `layout.py`, `node_gate.py`, `apply.py`, `stray_tool_config.py` |
| ruff | 26 |

The facts that repeat per tool: the stack it belongs to, where its config lives, its cache setting, which gate step runs it and what that step reads, what it hides from the gate, what it replaces, how it is installed, which recipe it adds. Each fact has its own table today (`profiles/*.toml` roles, `step_inputs.toml`, `root_files._CACHES`, `one_config.Tool`, `hidden_files` readers, `banned_tools.toml`, `stray_tool_config._OWNED`, `apply._FIXES`).

The class of bug this produces (fda-docs-agent items 25, 27, 30, 38): two places each hold half of a decision and drift.

## The unit: a tool descriptor

One file per tool, `tools/<id>.toml`, data first. Code only where a behaviour cannot be data (a custom reader), as a module the descriptor names.

```toml
id = "ruff"
title = "Ruff: lint and format"
stacks = ["python", "python-uv"]        # where it can apply; the tool says so, no row says it for the tool
fills = ["linter", "formatter"]         # the stack's role slots it can fill
replaces = ["flake8", "black", "isort"] # what its presence makes banned (today banned_tools.toml)

[[config]]                              # where its settings live: any mix, first found wins
kind = "file"       # a file: ruff.toml, .ruff.toml
path = ["ruff.toml", ".ruff.toml"]
[[config]]
kind = "table"      # a table in a manifest: pyproject.toml [tool.ruff]
file = "pyproject.toml"
table = "tool.ruff"
[[config]]
kind = "key"        # a key in JSON: package.json "knip"
file = "package.json"
key = "knip"

[cache]            # a setting that must point under .cache/ (today root_files._CACHES)
setting = "tool.ruff.cache-dir"
value = ".cache/ruff"

[step]             # its gate step and what the step reads (today step_inputs.toml)
name = "lint-changed"
inputs = ["*.py", "*.pyi", "*pyproject.toml"]
snippet = "snippets/ruff.just"

[hides]            # what it can hide from the gate (today hidden_files readers)
keys = ["tool.ruff.exclude", "tool.ruff.extend-exclude", "tool.ruff.lint.exclude"]
base = "config-folder"   # a pattern is read relative to the folder holding the config

[install]
add = ["uv", "add", "--dev", "ruff"]
```

`kind = "table"` and `kind = "key"` are first-class, because a tool's config is often a section, not a file.

## The composition root

One function, `compose(profile, modules) -> {folder: [tool]}`, the only place that interconnects things:

1. For each folder, its stack comes from detection or a declared `[[module]]`.
2. The stack profile declares its role slots (linter, formatter, types, architecture, coverage, spelling, data quality, ...) and the one standard tool per slot, by tool id. A slot with no tool is a gap, exactly as a role with no setup is today.
3. A tool applies to a folder only if the folder's stack is in the tool's `stacks`.
4. A different tool in a slot is a confirmed exception (ADR 0042), never a silent choice.

Every row that today keeps its own table reads `compose()` instead.

## What a tool exposes, and what rows derive

| the descriptor says | rows and verbs that derive from it |
|---|---|
| `stacks` | `layout.no-stray-tool-config`: a config of a tool whose stacks are all absent is stray (replaces `_OWNED`) |
| `config` | where every row looks for it; `layout.one-config-per-tool`; `layout.root-files-in-config` |
| `cache` | `layout.root-files-in-config` cache check, with the `../` prefix for a folder not at the root |
| `step` | `gate.step-inputs` defaults; the rendered recipe snippet |
| `hides` | `stack.hidden-files`, with patterns read relative to the config's folder (the item 27 fix, once) |
| `replaces` | `tools.<family>` banned rows and `blueprint apply` replacements |
| `install` | `blueprint apply` installs a missing tool on the owner's yes (ADR 0042) |
| `fills` | the stack's `stack.<stack>.<role>` rows |

## The structural guard

An architecture test: a tool's id and config file names may appear in its own descriptor, in docs and in tests, and nowhere else in `src`. This is the prevention by class: a second table naming a tool fails the gate, so the scatter cannot return.

## Migration (strangler, one fact at a time, verdicts unchanged)

1. Descriptor format and loader, with `ruff` and `biome` only; no row reads it yet.
2. `layout.no-stray-tool-config` reads `stacks` (deletes `_OWNED`).
3. `cache` replaces `root_files._CACHES`; `hides` replaces the `hidden_files` readers for those tools.
4. `step` replaces `step_inputs.toml` entries; `replaces` merges with `banned_tools.toml`.
5. Stack profiles name tools by id instead of prose; the `compose()` function owns slot filling.
6. The guard test turns on, tool by tool, as each tool's facts finish moving.

Each step passes the audit of shelf and a2kay with identical verdicts before and after (the rule the plugins mission used).

## Judgement

| point | verdict |
|---|---|
| tool as the unit of encapsulation, below the plugin | ✅ the scatter is measured (8 and 26 files) and caused four reported bugs |
| descriptor as TOML data first | ✅ a third party can ship one the way it ships a plugin manifest |
| a section in `pyproject.toml` or a key in `package.json` as a config location | ✅ required: ruff, coverage, codespell, knip already live there |
| descriptor grows into a second config language | ❌ risk: cap it at the fields above; behaviour that needs code is a named module, not a new DSL field |
| a tool-level override per folder | ❌ refuse: one standard per slot (ADR 0042); a different tool is a confirmed exception |
| rewrite all 26 ruff files now | ❌ refuse: migrate by fact, verdicts unchanged at each step |

## Relation to plugins

A plugin stays the unit a repo switches on or off and the owner of rows. A plugin may own tools (`python` owns ruff, pyrefly, pytest, deptry); a tool belongs to exactly one plugin. The plugin manifest gains a `tools` list; nothing else about plugins changes.

## Open questions for the owner

1. Descriptor home: `packages/blueprint/src/blueprint/tools/*.toml` beside `plugins/`, or inside each plugin's folder?
2. Data quality and architecture tools (import-linter, dependency-cruiser, great-expectations-class tools): same descriptor, or a `kind` that adds role-specific fields?
3. Does this land before or after the render-not-proxy decision (`.16`)? The descriptor's `step.snippet` renders into the justfile either way, so it does not depend on it.
