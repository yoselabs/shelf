# Tool adapters: one place per tool (design v2)

Status: proposal, 2026-12-17, v2. v1 proposed a TOML descriptor per tool under the plugin. Two independent reviews (Fable, and a stand-in for the Astra auditor of 2026-12-13, working from that audit's method) read the code and rejected parts of it. This is the reconciled version. Nothing here is built.

Owner direction: a tool encapsulates everything about itself; the tricks live next to the tool; a repo can swap a tool (uv for pip) by adding another wrapper; declarative where possible, and the owner suspects it is not possible everywhere.

## Owner decisions, 2026-12-17 (supersede anything below that disagrees)

Quoted from the owner's replies in this design thread; each is a decision, not a proposal.

| # | decision | effect on the design |
|---|---|---|
| 1 | Nobody enables a plugin by hand. Applicability is derived from what the folder is (language, frameworks) and from the tools found. | A plugin is code packaging only, invisible to the owner. The `[plugins]` on/off switch becomes an exception record. |
| 2 | Blueprint is opt-out with a reason and a review due date, never opt-in. | The exception record (`decided_by`, `confirmed_on`, expiry) is the only way to diverge. |
| 3 | Nothing configured for a slot: complain and set it up. | An unbound requirement fails; ADR 0042 installs the standard tool. |
| 4 | One standard tool per requirement (ruff, pyrefly, uv). Several tools may serve one slot; the standard is one, and any other set is a dated exception (pyright, mypy, pip, both pyright and pyrefly). | `Binding.source` is `standard` or `exception`. No accepted-set lists. |
| 5 | Blueprint is a heavily opinionated solution. Named presets (modern, bleeding edge, "Google standard") are a future idea, not designed now. | No preset axis in any record. |
| 6 | Adapters only for the standard tools. No wrapper for pyright or mypy until a repo needs one, and then it is an exception. Blueprint must still be able to say what is wrong, what is off and what to change in a repo using a tool it has no adapter for. | The foreign-tool descriptor stays minimal: id, the requirement it serves, how to detect it. |
| 7 | Three layers: universal requirements (vertical slicing, size, tests, secrets, one shape; any language), language requirements (lint, types, package manager), framework requirements (REST framework, CSS such as Tailwind). | `stack` as a registry entry goes. A module's stack is its language plus its frameworks, derived. |
| 8 | Terraform: language (HCL). CDK: language (TypeScript) plus framework (CDK is one). | Infra tools are not a fourth layer. A `[[module]]` must be able to name a non-node, non-python language before this lands. |

Consequence for the nouns: Plugin no longer answers "what does the repo switch on". Repo, Module, Language, Framework, Requirement, Tool, Binding remain; Stack is dropped as a noun and `python-uv` as a name (the language is `python`; uv is a binding).

## What changed from v1

| v1 | v2 | why |
|---|---|---|
| TOML descriptor per tool | one Python module per tool: a frozen dataclass of literals plus methods | the data/code line measured in `hidden_files.py`: ruff excludes are plain lists, but `per-file-ignores` only when `ALL`, Biome `!` negations, Biome v1 vs v2 and header greps are conditions. A TOML field with a `when` is a second config language. |
| descriptor beside `[[role]]` blocks | roles split into **Requirement** (what the stack needs) and what a tool **provides** | the 78 `[[role]]` blocks already act as descriptors; a second one duplicates them |
| tool belongs to one plugin | a **Binding** carries the scope; typos, gitleaks and mise bind more than once | one-plugin ownership breaks on tools that span stacks |
| `compose()` beside the profile | `bind(state) -> [Binding]` built on `load_state().modules` | no new root; the first row that reads it earns it |
| guard: a tool name appears in one file | guard: an `any-arch` rule with exact-count rows on config-file literals (`"ruff.toml"`, `"biome.json"`); today's count is the backlog | a name grep fails on docstrings, `noqa` lines and banned-tool patterns |
| third parties can ship a tool | dropped | it reopens the 2026-11-21 decision against third-party plugins, with no trust model |
| `[install]`, `[step].snippet` in the descriptor | an adapter method, later | each is a bigger design than the descriptor |

## Tool and plugin are orthogonal, not two tiers

- **Plugin**: code packaging that owns rows. Owners never switch it (decision 1).
- **Tool adapter**: a wrapped external program with its own version and config.
- The test is two independent questions. Has it an executable with its own version and config: adapter. Is it a group of rows and adapters shipped together: plugin.

| thing | adapter? | plugin? |
|---|---|---|
| ruff, import-linter, a Dockerfile linter | yes, inside `python` or `dockerfile` | no |
| great-expectations | yes | a new `data-quality` plugin |
| mise, beads, prek | yes, one repo-wide adapter | yes, a plugin that holds it |
| `layout`, `gate`, `release` | no | yes, rows only |

## Ontology

Three nouns, three questions. **Stack**: what is this folder (detected or declared from files; `profiles/*.toml`)? **Tool**: which program serves a need? **Plugin**: what does the repo switch on? Stack is neither a plugin nor a field on one: one stack spans plugins (`python-uv` sits under `python` and `uv`), and one plugin spans stacks or none (`gate`, `layout`, `mise`).

The name `python-uv` bakes a tool into a stack. Under this design the stack is `python` and uv is a Binding, which is exactly the pip swap. Splitting it changes row ids (`stack.python-uv.*`), so overrides keyed to them stop matching: do it when the first real swap arrives, not before.

- Repo 1—n Module (`[[module]]`; folder, module and vertical are one noun). Module n—1 Stack. Only node and python can be a `[[module]]` today; the other stacks have no folder to bind.
- Stack 1—n **Requirement** (linter, formatter, types, architecture, tests, coverage, spelling, data quality). A requirement is what the stack needs; some have no tool (`toolchain`).
- **Tool** `provides` 0..n requirements. The standard picks which tool serves a requirement per stack: usually one, two for node `linter` (Biome and `tsc`).
- **Binding** = (Module or Repo, Requirement, Tool, source: `standard` or `exception`). Scope belongs to the binding, not the tool.
- Tool 1—1 Adapter, 1—1 **Pin** (its one home for the version), 1—n ConfigAt (a file, a TOML table or a JSON key).
- **Foreign tool** = a tool that provides a requirement and is never bound in this repo. Banned-tool rows derive from it, so `banned_tools.toml` (keyed by the replacement today) stops being a second table.
- Plugin 1—n Adapter, 1—n Row.
- Step n—n Requirement. A step is not owned by one tool (`lint-changed` runs ruff and codespell); its inputs are the union of its bound tools' inputs.
- Rows: a requirement row reads bindings and names no tool. A row only one tool can have (`ruff-rules-kept`) comes from that adapter's `rows()`.

## The contract (sketch)

```python
class ConfigAt(NamedTuple):            # a file, a TOML table or a JSON key
    file: str
    pointer: tuple[str, ...] = ()      # () = the whole file

@dataclass(frozen=True)
class Tool:                            # literals only; the first `when` or precedence becomes a method
    id: str
    binds: frozenset[str]              # stack ids and/or "repo"
    provides: frozenset[str]           # requirement ids
    configs: tuple[ConfigAt, ...]
    pin: ConfigAt                      # the one home of its version
    install: tuple[str, ...]
    supersedes: tuple[str, ...] = ()   # foreign tool ids

class Adapter(Protocol):               # whatever needs the repo
    tool: Tool
    def settings(self, at: Scope) -> Settings: ...        # merged; each key keeps its source file
    def hidden(self, at: Scope) -> Iterable[Hidden]: ...  # repo-relative, resolved once
    def step(self, at: Scope) -> StepPart | None: ...     # recipe text and inputs, rendered
    def rows(self) -> Iterable[Check]: ...                # rows only this tool can have
    def fix(self, at: Scope, f: Finding) -> Fix | None: ...
```

- No `run`: blueprint renders, never proxies (the 2026-12-17 render-not-proxy direction). `blueprint gate test` already proxies (ADR 0029); model it as an adapter that provides `tests`.
- "First config found wins" is false for ruff: `_python()` merges `ruff.toml`, `.ruff.toml` and `[tool.ruff]`. `settings()` merges and remembers each key's source file.
- The tricks live in the adapter module: the Biome `ignore` lists, the `extend` lambdas, `ruff_rules.py`, the `hidden_files` readers per tool.

## Swapping a tool (uv for pip)

1. Add `pip` as a tool module: `provides` the package-manager requirement, with its own config locations, pin, install and `supersedes`.
2. The repo gets it one of two ways, and both are the same record. As a different standard: one line where the stack names its tool for that requirement. As a repo exception: a Binding with `source = exception`, carrying today's override fields (`decided_by`, `confirmed_on`, expiry) keyed module + requirement + tool id. The tool id must be a shipped adapter that provides the requirement: no unknown tool, no undated exception, and `layout.exceptions-confirmed` counts it.
3. Rows that named uv now read the binding. Foreign-tool rows follow: with pip bound, uv is the foreign tool and pip is not.
4. The test of the design: step 1 plus one line, or one exception record, and nothing else changes. If a swap touches a third file, the encapsulation failed.

What stays declarative is the exception record and the facts that are literals. The adapter is code. That is the honest limit of "declarative".

## Where it lives (first slice, built 2026-12-17)

`packages/blueprint/src/blueprint/tools/`: one module per tool (`ruff.py`, `pyrefly.py`, `biome.py`, `typescript.py`), each exporting a `TOOL` (`base.Tool`: `id`, `language`, `header` as literals, `hidden` as the first method). `tools/__init__.py` holds `TOOLS` and `serving(language)`. A module becomes a package when it outgrows the size cap. `config_at.py` is the shared reader (TOML, JSONC, git listing, glob reach), the shelf candidate. `hidden_files.py` stays the judge: it asks `serving(language)` for each tool's `hidden`, then matches the result against `allow.toml`. Only `hidden` has moved; step, rows, install and the 24 to 26 other files that name ruff move one capability at a time.

## Shelf, and what does not go there

- ✅ A config-location reader: file, TOML table or JSON(C) key to a value, its source file and base folder. Four helpers in three files today (`_read_toml`, `_jsonc`, `_table`, `toml_table`). Extract per ADR 0006; name by the domain's thing (`any-config-at` is a candidate, not a decision).
- ❌ The adapter protocol as a package: one consumer, blueprint's vocabulary.
- Untested: `plugin-surface` (`PluginManifest[T]` and `load_surface`, a2web's, candidate) has this shape: a declarative manifest and a loader that drops unavailable plugins. Adopt it for adapters, or record why not, before writing a loader.

## Failure modes and the cheapest experiment for each

| failure | experiment (under a day) | pass |
|---|---|---|
| adapters turn out mostly code, so the data model is a ceremony | port only `hidden` for ruff and biome; count literals vs methods | literals cover 80% of fact-bearing lines; each leftover is a named method |
| the guard cannot hold: `banned_tools.toml` is keyed by the replacement, `one_config.TOOLS` lists eslint, `ruff_rules.py` and `gate_py.py` are whole behaviours | write the guard first as an `any-arch` rule with exact-count rows on `"ruff.toml"` and `"biome.json"` | today's violations are the known scatter, at most 3 false positives from prose |
| binding moves row ids, versions or `set_hash`, so overrides stop matching | audit shelf, a2kay and fda-docs-agent before and after | byte-identical audit JSON |
| reading cost: `ctx.toml` re-parses text on every call; the shelf pays about 20 ms per file open | prototype the resolver for 10 tools, time `blueprint check` | at most 5% slower, new file opens counted before the run |

## Experiment results, 2026-12-17

Counted on `hidden_files.py` as it stands (`_python` lines 187-202, `_node` lines 209-223). A tally on paper, one pass, not cross-checked, and **not a port**: no adapter code was written or run.

| tool | facts | literals | methods left over |
|---|---|---|---|
| ruff | 14 | 12: config files (`ruff.toml`, `.ruff.toml`, `[tool.ruff]`), four exclude keys, three `per-file-ignores` places, header regex, kind labels | the merge of the three files; the `ALL` filter on per-file-ignores |
| biome | 11 | 8: file names, `files.includes`, three `ignore` places, suffix tuple, header regex | first-file-wins between `biome.json` and `biome.jsonc`; the `!` negation strip; the includes-gap computation (needs the file listing and the glob engine) |
| both | 25 | 20 (80%) | 5, plus shared helpers: the JSONC parser, the glob reach, `_join`/`_norm` |

Reading against the pass line (at least 80% literals, at most 2 leftovers per tool): both together meet the first, ruff meets both, biome fails the second with 3 leftovers. The leftovers are named and small; two of them (merge, first-file-wins) are one rule, "how several config locations combine", which belongs in the config-location reader. So the data model holds for these two tools; it does not hold for the includes-gap, which is code.

Experiment 2 baseline (literal sites in `packages/blueprint/src`, by file): `"ruff.toml"` 10, `"biome.json"` 6, `"pyrefly.toml"` 6, `".importlinter"` 2, plus 3 data files (`profiles/node.toml`, `profiles/python-uv.toml`, `banned_tools.toml`). About 22 places collapse into one per tool. The false-positive count needs the AST rule, not written.

**Defect, settled 2026-12-17:** ruff reads one config file whole, never a merge: `.ruff.toml`, else `ruff.toml`, else a pyproject with `[tool.ruff]` (probed with `ruff check --show-settings` on a folder holding all three). Blueprint had two readers that both got it wrong, differently: `tools/ruff.py` merged the three, and `ruff_rules.py` took the first file that had a lint table (or an exclude), so a `.ruff.toml` with no `lint` table let a pyproject's rules count. Both now ask `tools.ruff.resolve`. The `extend` chain and the nested package configs followed (bead `.97`): `tools.ruff.chain` merges as ruff does (a plain list or map is replaced by the child's or inherited; `extend-exclude` and `extend-per-file-ignores` keep both; a pattern is read from the folder of the config that wrote it), probed with `--show-settings`. On this repo the audit still lists 12 hidden, no new one from the 47 package configs.

**Call:** go on to a real port of `hidden` for ruff and biome, with the 48 existing `hidden_files` and `stack_roots` tests as the oracle (a port passes when they stay green and no new file open is added). Stop if the includes-gap or the merge rule cannot be a method on the adapter without the adapter importing blueprint internals.

## Not on the first map

- A tool's version changes its config schema (Biome v1 and v2 are both read today): the adapter depends on the pin. The pin's home is undecided (`.17`) and sits in another plugin than the tool.
- "Provide typical configuration" collides with ADR 0004 ("drift is acceptable", the consumer owns the copy) under ADR 0042. Rewrite ADR 0004 first (`.16`).
- Foreign tools need descriptors to be found and removed. Expect more of them than standard ones.
- v1's counts were loose: biome is named in 8 files; ruff in 24 to 26 by grep, about 14 with real logic. v1's table of repeating facts missed the version pin, the rule content (`ruff-select`, `ruff-ignore`), the hook entries, the `extend` mechanism and tools sharing one file (`tsconfig.json` and `biome.json` are both `one_config` entries).

## Order of work

1. Experiment 1 and the guard-as-`any-arch`-rule experiment (above). Stop if the first fails.
2. `layout.no-stray-tool-config` reads `Tool.binds` for `ruff` and `biome` (deletes `_OWNED`); `root_files._CACHES` reads `ConfigAt`.
3. The config-location reader moves to the shelf once two adapters use it.
4. `bind(state)` is written when a second row needs it.
5. ADR 0004 rewrite (`.16`) before any adapter renders typical configuration.

## Unverified

Env vars, editor settings and CI facts per tool; whether `layout.py` and `hidden_files.py` hold one real fact each; whether the second `concerns/stacks/hidden_files.py` duplicates the top-level one; real audit timing; whether `any-path-glob` already covers the glob helpers in `hidden_files.py`; the mapping of consumer-report items 25, 27, 30 and 38 to scatter is a reading of their headings, and item 38 is unrelated to it.
