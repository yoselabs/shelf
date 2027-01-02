# The blueprint rule floor

Owner's direction: one strict rule set per language, demanded by blueprint, inherited by each repo (add only), no warnings,
comments and docstrings banned unless a program reads them, no room for an agent to excuse itself.

Inputs: `ruleset-comparison.md` and three research reports (evidence, configs, evasion), none committed. No source measures size
limits, strictness levels or comments-as-excuses: those choices are judgement. Choices the owner did not state are
decided_by: agent.

## Rules

From the owner:

- a rule fails the run or is off; a warning a tool prints fails the run;
- a repo extends the base file and only adds; the exit is the owner's `[[approval]]`, one rule in one file;
- comments and docstrings are banned unless a program reads them.

| rule | decided_by |
|---|---|
| Ruff: `select = ["ALL"]` plus preview rules by name, minus a reasoned off list, pinned; complexity 10; line length 140 | agent |
| Pyrefly: strict preset, every error kind but six | agent |
| `SIM105` off: it rewrites `try/except/pass` into `suppress(Exception)`, which no rule flags | agent |
| Custom rules are AST rules (ast-grep, pinned), run on the `git ls-files` list | agent |
| Biome 2.6.11 pinned: recommended plus the added rules, each an error, listed in `stacks/node/floor/biome.base.json` | agent |
| tsc: `strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes` (`stacks/node/floor/tsc.base.json`) | agent |
| The one override in the base: `noCommonJs` off in `*.cjs` and `*.cts` | agent |
| `banned-api` entries whose message names the replacement (not built) | agent |

A folder the owner excepted from detection (the `detection` override) is fixture code: neither the floor nor the comment ban
judges it (decided_by: agent).

## Read by a program (what stays)

- Shebang, coding line, PEP 723 block.
- A bare tool directive: `noqa`, `type: ignore`, `pyrefly:`/`pyright:`/`mypy:`, `pragma: no cover|no branch`, `fmt:`/`isort:`/`ruff:`,
  `lossy-ok: <category>`, the codespell ignore directive, `shellcheck <key>=<value>`, `@ts-*`, `biome-ignore`, triple-slash reference,
  `sourceMappingURL`, `__PURE__`, `a2effect: may-raise|defect-ok`, `verbs: raw <reason>`, `strict: no -e`. Prose after a Python, shell or `@ts-` directive fails; its reason goes in the approval record.
- A docstring of: a function decorated `@verbs.read|write` or `@<x>.tool|command|callback|group|resource|prompt|get|post|put|patch|delete`;
  a class deriving `BaseModel` or `BaseSettings` by name; a module that uses its own `__doc__`.
- A function registered by `app.tool(fn)` or `server.tool(fn)` needs `description=` (the rule fails it, outside `tests/`).
- Files blueprint renders (`.config/blueprint/`) and declared generator outputs are not judged.

Not seen by the rule, so the text must be passed explicitly:

- `VerbCli` / `GroupedCli`: `docs={verb: text}` (the rule fails a call without it, outside `tests/`).
- A check's `applies` function: assign `__doc__`.
- `app.include(cls)`: pass `description=`. A schema class that derives a model indirectly, a dataclass, an `Enum`, a `TypedDict`,
  a `Cli(commands=)` function: nothing detects these.

`blueprint gate comments [--fix]`; also in `gate lint`, the commit hook and the row `stack.comments-banned` (sealed).

## Counted, shrink-only

| what | record |
|---|---|
| ruff, pyrefly, biome and tsc findings, per (rule, file); format, assist and syntax errors are never frozen | `.config/rule-floor.json` (`blueprint gate baseline --lock`) |
| broad except, `suppress(Exception)`, cast, `Any`, test skip and xfail, patch of own code | `.config/constructs.json` |
| silencer comments | `.config/escapes.json` (both: `blueprint gate escapes --lock`) |

Superseded by the comment ban: caps on docstring and comment-block length.

## JavaScript and TypeScript

- Each biome config reaches `.config/blueprint/biome.base.json` through `extends`, each `tsconfig*.json` reaches
  `.config/blueprint/tsconfig.base.json`. A package config the floor cannot read is refused.
- Another `@biomejs/biome` or mise pin fails (`floor:biome.version`).
- Judged by the rendered node `lint` and `types` steps and by `js-lint` (loose files, the base as their only config).

## Holes left

- `[[approval]]` lives in the repo's own file; nothing shows who wrote `decided_by = "owner"`. Needs a check outside the agent's tree.
- `--no-verify` is stopped only by a written rule.
- `init` and `apply` write no `extends` line for a biome config or tsconfig: the failing step names it.
- blueprint-v0.46.0 has no suppression count: a consumer's are uncounted until the next release.

## How repos get green

`blueprint gate comments --fix`, ruff safe fixes and format, then freeze what is left per (rule, file); counts only fall.
