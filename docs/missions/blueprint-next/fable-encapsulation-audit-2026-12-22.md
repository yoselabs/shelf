# Blueprint encapsulation audit (2026-12-22)

Question (owner): are mechanisms isolated from each other, are stacks encapsulated from each other, is the generic part distilled.
Answer: no on all three. The data seams exist (profiles, plugin manifests, tool adapters); the code does not go through them.

## 0. Base and method

| Item | Value |
|---|---|
| Code | this worktree, `962cda40`, blueprint 0.45.3: `packages/blueprint/src/blueprint`, 230 modules, 27.5k lines |
| Import graph | grimp (the repo's import-linter engine), read-only. Built twice: with `TYPE_CHECKING` imports (what the repo's import-linter sees: `[tool.importlinter]` does not set `exclude_type_checking_imports`) and without (what runs). Deferred imports (8 `PLC0415`) count in both. Numbers are the first build unless marked |
| Contracts | each candidate tested with a transitive search over both graphs (import-linter `forbidden` is transitive by default); fixes simulated by removing edges and re-running. Nothing in `pyproject.toml` touched |
| Groups | my classification of the 120 flat top-level files plus `concerns/` and `tools/` into ten mechanisms (section 2.1). The code has no such folders: that is finding 1 |
| Co-change | `git log` `blueprint-v0.43.13..HEAD`, 155 non-merge commits touching the package's `.py`, `.toml`, `.just`. Data files folded into the mechanism that owns them; `__main__.py` not counted as a mechanism |
| Not seen by grimp | `concerns/__init__.py:53` loads the 44 row modules by `importlib` string; rendered recipes call modules by text. Both measured by `rg` instead |
| Not run | no gate, no engine run, no consumer. Behaviour claims come from source |

## 1. Verdict

| # | Finding | Evidence |
|---|---|---|
| 1 | One flat folder of 120 files is ten mechanisms with no boundary. Of 22 isolation contracts I tried, 1 passes (same result with and without `TYPE_CHECKING` imports). The one existing guard stops at `concerns/` | section 2.3 |
| 2 | 49% of commits touch two or more mechanisms, 23% three or more; `apply.py`, `status.py`, `__main__.py` are the top three churn files (26, 25, 22) | section 2.5 |
| 3 | The kernel imports two rows (`facts.py:19-20`) and holds two deferred-import cycles. A gate step that needs two list helpers loads 19 engine modules | section 2.2 |
| 4 | The engine's own settings live in the Python stack's `pyproject.toml` (`config.py:461-479`). A repo with no Python has no home for gate settings. This is the deepest stack leak. The roadmap covers the waivers half (B4); I found no item for `[tool.blueprint.gate/test/verify]` | section 3.1 |
| 5 | Python is the default, node is the exception, everything else is "not node". `Context.py_folder()` sits in the generic context (`model.py:386`); `structure._kind` returns `python` for any stack that does not start with `node` (`structure.py:31`) | section 3 |
| 6 | Adding a data-only stack costs 3 files. Adding a stack with a rendered gate costs what node cost: node logic sits in 27 Python files across all 10 mechanisms. The `node` plugin owns zero modules (`plugins/node.toml`) | section 3.3 |
| 7 | A tool's facts have seven homes. The 2026-12-17 tool-adapter design (owner-decided, `tool-plugins.md`) is 4 of 13 tools, one capability (`hidden`) built | section 4 |
| 8 | The fix for a row is not owned by the row: `apply._FIXES` (`apply.py:253`) is a dict keyed by row id holding pnpm, biome, uv and prek code inside the generic write path | section 2.4 |
| 9 | Building the 70 items on this shape: each item adds a line to 3 to 5 central files that every other in-flight item also edits. Parallel agents will collide there, and each collision is a release defect class you already measured | sections 2.5, 8 |

Harsh summary: blueprint enforces `layout.service-structure` (25 files a folder, ADR 0043) on consumers and holds 120 files in one folder itself. It asks consumers for an import-linter layers contract (`profiles/python-uv.toml`, role `architecture`) and has none inside its own package: the three contracts in the root `pyproject.toml:586,712,1438` only separate packages.

## 2. Axis A: mechanism coupling

### 2.1 The ten mechanisms hiding in the flat folder

| Group | What it is | Modules | Lines | Commits (of 155) |
|---|---|---:|---:|---:|
| kernel | `model`, `config*`, `profile`, `facts`, `plugins`, `waivers`, `stack_manifests`, `module_decl`, `reads`, `listing`, `toml_*` | 22 | 3,609 | 31 |
| tools | `tools/*`: per-tool constants and 4 adapters | 15 | 360 | 16 |
| rows | `concerns/**` | 91 | 8,304 | 71 |
| py_step | gate-time Python steps: `gate_py`, `gate_test`, `gate_units`, `unit_runner`, `gate_hook`, `gate_fix`, `dep_audit`, `stdlib_shadow`, `preset`, `ruff_rules`, `import_sort`, `coverage_lint`, `size`, `pyproject_shape` | 14 | 2,139 | 19 |
| node_step | `node_gate`, `node_test`, `node_audit`, `biome_format` | 4 | 608 | 5 |
| other_step | `secret_scan`, `guard*`, `guards_gate`, `images_gate`, `workflows_gate`, `ratchet`, `protected`, `generated`, `hidden_files`, pins | 12 | 1,206 | 13 |
| render | `render`, `gate_graph`, `hook_config`, `module_parts`, `snippets`, `agents_*`, `template`, `workspace_init`, `dev_session`, `own_recipes`, `tool_manifest`, ... | 17 | 2,280 | 27 |
| audit | `runner`, `tally`, `checkpoints`, `report`, `audit_*`, `owner_*`, `exceptions_table`, `verification` | 10 | 1,513 | 18 |
| write | `plan`, `apply*`, `predicted`, `status`, `init*`, `hidden_files_fix`, `reconcile`, `receipt*`, `relay` | 17 | 2,521 | 67 |
| migrator | `shelf_*`, `migration*`, `snapshot_patch`, `impact`, `release_*`, `upgrade*`, `import_*`, `versions` | 22 | 3,761 | 18 |

Direct import edges, row imports column (`.` = none). A clean layering would be lower-triangular.

| from \ to | kernel | tools | rows | py_step | node_step | other_step | render | audit | write | migrator | cli |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| kernel | . | 3 | **2** | . | . | . | **2** | . | . | . | **1** |
| tools | 4 | . | . | **1** | . | . | . | . | . | . | . |
| rows | 100 | 38 | . | **8** | **3** | 3 | **41** | **1** | . | **5** | **1** |
| py_step | 15 | 11 | . | . | **1** | 4 | . | **2** | . | . | . |
| node_step | 4 | 6 | . | **1** | . | 1 | 2 | . | . | . | . |
| other_step | 15 | 2 | . | 1 | . | . | . | . | . | . | . |
| render | 24 | 2 | . | **1** | **3** | 3 | . | . | . | 1 | . |
| audit | 22 | . | 8 | 1 | 1 | 1 | 2 | . | . | . | . |
| write | 27 | 9 | **10** | **4** | **2** | 2 | 15 | 15 | . | 17 | . |
| migrator | 28 | 5 | . | . | 1 | . | 5 | 4 | **2** | . | . |

`rows -> render 41` is mostly two readers misfiled as render: `gate_graph` 21 and `hook_config` 10. They are read models of the repo's gate and hooks and belong in the kernel. That reclassification alone removes 31 of the 41.

### 2.2 Cycles and god modules

| Item | Evidence | Verdict |
|---|---|---|
| Kernel cycle | As import-linter sees it: 9 modules (`model`, `config`, `profile`, `facts`, `waivers`, `module_decl`, `stack_manifests`, `concerns.secrets.secrets`, `concerns.stacks.cli_parse`), closed by two `TYPE_CHECKING` edges (`model.py:27-28`). At run time: two pairs held apart by deferred imports, `config <-> model` (`config.py:463`) and `facts <-> profile` (`facts.py:186,204`). In both: `facts -> concerns.secrets.secrets` (`facts.py:19`), `facts -> concerns.stacks.cli_parse` (`facts.py:20`) | refuse. The kernel imports rows, so no "X never imports rows" rule holds for anything that imports `profile` or `facts`. The 9-module form is a typing smell, not a runtime fault |
| `model.py` | fan-in 117 of 230. Holds seven things: verdict types, `Profile`, `Context`, `REGISTRY`, the file walk with its `_TREES` cache (`:90`), `DOCKERFILES` (`:143`), `python_folder` (`:300`), `UNITY_CACHES` (`:59`) | split. Types and registry are kernel; the walk is a filesystem service; the last three are stack facts |
| Write cycle, 7 modules | `status -> apply, apply_write, predicted`; `apply_write -> apply`; `apply -> concerns.gate.gate_check_managed -> gate_recipes -> __main__` (`gate_recipes.py:119`) `-> status` | refuse. A row imports the CLI to learn its flags. Flags are data: move `known_flags` to a leaf |
| `runner <-> tally` | `runner.py:11`, `tally.py:11` | small, merge or invert |
| `apply.py` | 369 lines, fan-out 18, 7 direct row imports (`apply.py:19-24`), transitive closure 149 of 230 modules | the write path knows individual rows by name |
| `render.py` | 539 lines, fan-out 21, imports `gate_py`, `node_gate`, `images_gate`, `workflows_gate`, `guards_gate`, `dev_session`, `adr_index`, `workspace_init` and composes them by hand (`render.py:155-229`) | the composer is a ladder, section 3 |
| `concerns/gate/gate.py` | fan-out 25: a hand-written index of its 24 sibling files | harmless, but it is the plugin manifest written a second time |

What a gate-time entry point really loads (measured: `python -I -c "import blueprint.X"`, then `sys.modules`; each open costs about 20 ms under Defender):

| Step module | Blueprint modules loaded | Rows among them |
|---|---:|---:|
| `stdlib_shadow` | 1 | 0 |
| `secret_scan` | 11 | 0 |
| `dep_audit` | 19 | 0 |
| `guard` | 19 | 0 |
| `gate_py` | 20 | 0 |
| `size` | 22 | 0 |
| `gate_test` | 25 | 0 |
| `images_gate` | 34 | 5 |
| `protected` | 38 | 5 |
| `node_gate` | 39 | 5 |

`dep_audit` takes two list helpers from `model` (`dep_audit.py:26`: `as_strs`, `as_tables`) and loads 19 modules for them. The three that load rows do so through `profile -> facts`. `stdlib_shadow` is the shape every step should have.

### 2.3 Candidate isolation contracts, tested on today's graph

| # | Contract | Direct breaks | Result | First break |
|---|---|---:|---|---|
| A1 | audit never imports write or cli | 0 | passes statically | but at run time `runner -> importlib(concerns) -> gate_recipes -> __main__ -> apply` |
| K1 | kernel never imports rows | 2 | fails | `facts.py:19`, `facts.py:20` |
| K2 | kernel imports nothing above it | 5 | fails | `config_unknown -> template:10`, `values -> agents_block:25`, `testing -> __main__:21` |
| T1 | `tools/` is a leaf | 5 | fails | `tools/pyrefly.py:6 -> stdlib_shadow`; 4 x `-> config_at` (move `config_at` under `tools/`) |
| R1 | rows never import write or cli | 1 | fails | `gate_recipes.py:119` |
| R2 | rows never import render | 41 | fails | 10 after `gate_graph`, `hook_config` move down |
| R3 | rows never import the audit runner | 1 | fails | `gate_clone.py:16 -> audit_clone` |
| R4 | rows never import the migrator | 5 | fails | `tool_pins.py:17`, `stack.py:19 -> versions`; `shelf_renamed_imports.py:14`; `shelf_sources.py:7` |
| R5 | rows never import gate steps | 14 | fails | `stack.py -> gate_py, gate_test, gate_units`; 3 x `-> node_gate` |
| S1 | gate steps never import rows | 0 | fails, indirect only | every chain is `... -> model -> facts -> concerns.stacks.cli_parse` |
| S2 | gate steps never import audit, write, render, migrator | 4 | fails | `coverage_lint.py:16`, `import_sort.py:15 -> owner_card`; `node_gate.py:20 -> gate_graph, snippets` |
| X1 | Python steps never import node steps | 1 | fails | `coverage_lint.py:16 -> node_gate` |
| X2 | node steps never import Python steps | 1 | fails | `node_audit.py:26 -> dep_audit` |
| N1 | render never imports rows | 0 | fails, indirect only | via `profile -> facts -> concerns` |
| N3 | render never imports a stack's steps | 4 | fails | `render.py:31 -> gate_py, node_gate`; `module_parts.py:14`; `workspace_init.py:24` |
| A2 | audit never imports render | 2 | fails | `runner.py:11 -> agents_block, agents_docs` |
| M2 | only write and cli import the migrator | 6 | fails | R4's five plus `owners.py:11 -> versions` |
| G1 | generic (kernel, render, audit, write) never imports Python steps | 6 | fails | `apply_write.py:17`, `init.py:26`, `owner_rows.py:13`, `render.py:31` |
| G2 | generic never imports node steps | 6 | fails | `apply_write.py:17`, `init.py:26`, `module_parts.py:14`, `owner_rows.py:13`, `render.py:31`, `workspace_init.py:24` |
| G3 | generic never imports a Python tool module | 10 | fails | `tools.uv` from `stack_manifests`, `impact`, `upgrade`, `upgrade_steps`, `shelf_manifest_scan`, `release_impact` |
| G4 | non-Python rows never import Python tools or steps | 22 | fails | `layout.layout`, `layout.stray_tool_config`, `mise.no_ranges`, `gate.gate_clone`, `tools.banned` |
| G5 | rows outside a `node` folder never import node tools or steps | 11 | fails | there is no node folder: `layout.one_config`, `gate.gate_clone`, `gate.gate_module_declared` |

Without `TYPE_CHECKING` imports the pass/fail column is identical; only chain counts drop (S1: 19 to 6, N1: 9 to 6).

Simulated, not estimated: removing the two `facts -> concerns` edges turns S1 and N1 green on both graphs. Treating `gate_graph`, `hook_config`, `own_recipes`, `config_at`, `versions` as kernel leaves and removing the two `__main__` imports turns R1 and "nothing imports `__main__`" green, and leaves R2 at 8 direct breaks, T1 at 1, R4 at 3, S2 at 3.

Already held today: `tests/test_arch_plugin_imports.py` lets a row module import another plugin's row module only through a declared `requires`; all 13 cross-plugin row edges satisfy it. It is the right idea and it stops at `concerns/`: the other 139 modules (19.2k lines) have no rule.

### 2.4 Reach-ins that are not imports

| Reach-in | Evidence | Why it matters |
|---|---|---|
| Fix registry keyed by row id | `apply.py:253-266` `_FIXES`; row-id string literals outside `concerns/`: `audit_clone.py` 15, `apply.py` 12, `tally.py` 3, `apply_write.py` 3 | a new auto-fixed row edits the row, `apply.py` and often `apply_write.py`. Rows cannot carry their fix |
| Hardcoded row loader | `concerns/__init__.py:7-52`: 44 names typed by hand; 9 commits in ten tags | plugin manifests carry `modules` (`plugins.py:57`); a test keeps them equal to the files, but the loader reads the hand list. Two lists, every new row edits both |
| Module paths as an unversioned interface | rendered text calls 13 distinct `python -m blueprint.<module>` paths and 14 `blueprint gate <verb>` forms (`just/*.just`, `render.py`, `hook_config`) | moving a file is a consumer-visible change. This is what makes A11 (extraction) dangerous today |
| Engine commands matched by regex in stack data | `profiles/python-uv.toml` `gate = 'blueprint gate lint'`, `runs = ['\bgate_runner_python\b', ...]` | the standard proves a tool runs by grepping for the engine's own command spelling. Rename a verb, a row flips |
| gate-runner by text | no Python import (grimp: zero edges, good); about 80 text mentions in 20 files, `sys.executable -m` at 13 sites in 5 files (`unit_runner` 4, `gate_py` 4, `gate_test` 3, `gate_hook` 1, `gate_fix` 1) | the seam the engine-out-of-lock spike found. It is invisible to any import contract |
| Shared mutable state | `model.py:529` `REGISTRY` (global list, appended on import); `runner.py:26`, `checkpoints.py:25` `concerns.load()` at import time; `model.py:90` `_TREES` and `reads.py:33` `_NOW` ContextVars; `model.py:376` `Context.__getattribute__` records a read on every `.repo` access; `Context.notices`, `used_overrides`, `memo` (`model.py:341-348`) mutable bags every row writes | rows talk to the runner through side effects on the context. `status.py` dropping dead-exception notices (L2) is this design showing |

### 2.5 Co-change: the empirical coupling

| Measure | Value |
|---|---|
| Commits touching 1 mechanism | 79 of 155 (51%) |
| 2 mechanisms | 41 |
| 3 or more | 35 (four touched 6 or more) |
| Strongest pairs | rows+write 30, kernel+rows 17, migrator+write 16, render+write 14, render+rows 13, audit+rows 12, audit+write 12 |
| Top churn files | `apply.py` 26, `status.py` 25, `__main__.py` 22, `init.py` 16, `render.py` 15, `config.py` 12, `gate_clone.py` 12 |

`rows+write 30` is section 2.4's fix registry: 45% of write-path commits also edit a row. `__main__.py` (392 lines, 22 commits, excluded above) holds dispatch that belongs to each verb. The first, unfolded count (data files and the CLI as their own groups) gave 64%; 49% is the conservative figure.

## 3. Axis B: stack leakage

### 3.1 Stack names in generic paths

| Leak | Evidence | Verdict |
|---|---|---|
| Engine settings live in Python's manifest | `config.manifest` (`config.py:461`) resolves `<python folder>/pyproject.toml`; `[tool.blueprint.gate/test/verify/waivers]` parsed at `config.py:454`. `render._parts` starts with `gate_py.gate(repo)` (`render.py:154`) | refuse. Gate settings are generic. With the engine out of the lock this file is not even the engine's. Move all of it to `.config/blueprint.toml` |
| Python folder in the generic context | `Context.py_folder`, `Context.py` (`model.py:386-394`), `model.python_folder` (`:300`), `stack_manifests.python_stack_folder` (`:136`); `{py}` placeholder in profile data; 18 files, 51 uses | refuse. The generic concept is "the folder of stack S": `ctx.root_of(stack)` and a `{root}` placeholder |
| Text rewrite for the Python folder | `render._in_python_folder` (`render.py:109-123`) regex-rewrites every `uv run` in every rendered part | refuse. The spike adds a second regex on the same text (spike, seam item 4) and says itself it must become a rendered target |
| Stack ladder in the composer | `render._STACKS` (`:67`), `name == "python"` at `:164, :178, :219`; node, images, workflows, guards, generated each added by a hand-written line (`:156-172`, `:194-205`) | refuse. Each contributor should return one `StepPart`; the composer loops |
| Detection ladder | `stack_manifests.manifest_files` (`:75-107`): one `if` per stack; `{"node","node-tooling","python","python-uv"}` typed twice (`:112`, `:117`); go and rust detected with no profile (`:91`) | refuse. A detector belongs to the stack |
| Layout row | `structure._CODE` (`:22`) maps suffixes to two stacks; `_kind` (`:31`): not node means python; `_python_layout`/`_node_layout` picked by `if` (`:136`); the uv-workspace test inside (`:37`) | refuse. This is the T5 file |
| "No layout" stacks as a literal | `layout.py:66`: `{"nix", "shell", "compose", "dockerfile"}` | data that belongs on the profile (`family = "artifact"` already exists there) |
| Module stacks | `module_decl.MODULE_STACKS = ("node", "python")` (`:12`), `stack != "node"` (`:43`) | blocks owner decision 8 in `tool-plugins.md` (a module in another language) |
| dotnet inside the generic role judge | `stack.py:274` | already a bead (`shelf-89ey`) |
| Membership tests | `"python-uv" in profile.stacks` at 5 sites (`verifiable.py:45`, `bdd_rows.py:84`, `cli_parse.py:27`, `locked_parity.py:39`, `uv_tool.py:30`) | fine inside a stack's own rows; `cli_parse` is filed under `stacks/` (generic) and is Python |
| `m.stack == "node"` | 7 sites in generic files: `hidden_files.py:105`, `hidden_files_fix.py:39`, `owner_rows.py:65`, `node_gate.py:98`, `concerns/stacks/hidden_files.py:28`, `gate_module_declared.py:59`, `module_decl.py:43` | node as the special case of a Python-shaped engine |

Token spread (files mentioning it, of 234): `uv` 87, `pyproject` 63, `ruff` 31, npm/pnpm/package.json 24, biome/vite 22, docker/compose 19, pytest 17. Python tool names are in a third of the engine.

### 3.2 gate-runner packages

| Package | State |
|---|---|
| `gate-runner` | clean of imports from blueprint and from `gate-runner-python`. Pytest leaks in as output parsing: `recap.py:14,19`, `compact.py:5` read pytest's `FAILED` lines. Small; make the failed-id pattern something a step declares |
| `gate-runner-python` | correctly named and separate. The model to copy |
| Blueprint itself | no `blueprint-python` or `blueprint-node` counterpart. The split that was done for the runner was not done for the engine |

### 3.3 Cost of a new stack (go, rust), measured

| Tier | What you get | Files touched today |
|---|---|---|
| Data-only (how dotnet and nix exist) | role rows judged by regex over the gate text | 3: `profiles/<s>.toml`, `plugins/<s>.toml`, one branch in `stack_manifests.py`; plus `tool_versions.toml`, `tool_manifest.toml` if it has tools |
| Layout, module, service judged | `[[module]]`, `layout.service-structure`, caps | plus `module_decl.py`, `structure.py` (`_CODE`, `_kind`, a new `_go_layout`), `layout.py:66`, the two code-stack literal sets |
| Rendered gate with engine steps (what node has) | steps, inputs, install, fixes, hidden files, audit | node logic is in 27 `.py` files: rows 9, kernel 4, render 4, write 2, node_step 2, tools 2, audit 1, migrator 1, py_step 1, other_step 1. Only 4 of the 27 are node's own. A go stack built the same way repeats that |

Target: one folder per stack, zero edits outside it. Today the honest number is "3 for a stack blueprint cannot gate, about 25 for one it can".

## 4. Axis C: generic versus specific

### 4.1 One concept, several homes

| Concept | Homes today | Generic form |
|---|---|---|
| A tool's facts | `tools/<t>.py` (13, mostly constants: `tools/uv.py` is 7 lines), `profiles/*.toml` `[[role]]` (78 blocks, count from `tool-plugins.md`), `tool_versions.toml`, `tool_manifest.toml`, `tools.toml`, `concerns/tools/banned_tools.toml`, `step_inputs.toml` | the `Tool` adapter of `tool-plugins.md` v2. Owner-decided 2026-12-17; one capability built |
| Stack identity | profile name `python-uv`; render part name `python` (`render.py:68`); layout kind `python`/`node` (`structure.py:31`); module stack (`module_decl.py:12`); plugin id | one id per language; uv is a binding (owner decision 7) |
| Stack root folder | `python_folder`, `py_folder`, `python_stack_folder`, `node_gate.node_folders`, `Profile.stack_roots`, `stack_folders`, `[[module]].path` | `Service(path, language, frameworks)` list, computed once |
| An exception to a rule | `[[override]]`, `[[tool.blueprint.waivers]]` (three file locations, `waivers.py` docstring), `[profile] ignore`, `exemption.py` allow files (`.config/stdlib-shadow/`, `.config/dep-audit/`, `.config/hidden-files/`), `image_pin_exempt`, `[[shared]]`, `[plugins]` off, `[[ratchet]] baseline` | T4 gave one table for reading (`exceptions_table.py`). The writing side is still eight shapes. One record type: subject, row, kind (fact, debt, disagreement), reason, until, decided_by |
| A shrink-only number | `ratchet.py` + `gate.ratchets`; `structure.py` caps (fixed, not a ratchet); coverage floor (`gate_test`, profile `[[role.floor]]`); `clean_clone_seconds`; `ruff_rules` kept set | `Ratchet(name, measure, record)`; T5 wants this for layout |
| A gate step | `render._STACKS` tuples; `node_gate.plan` (own dataclass); `images_gate.STEP`; `workflows_gate.STEP`; `guards_gate.steps`; `config.Generated`; `settings.steps` (names only); `step_inputs.toml`; `.just` templates | `Step(name, argv, reads, needs, cwd, whole, quick, limits)`; T8's `[[step]]` is this record exposed to the consumer |
| Dependency audit | `dep_audit.py` and `node_audit.py`, same function names (`advisories`, `audit`, `main`), `node_audit -> dep_audit` import | generic: advisories against dated exceptions; per stack: how to obtain the report |
| Hidden files | `hidden_files._python` (`:62`), `_node` (`:74`), `hidden_files_fix`, `concerns/stacks/hidden_files.py` | `Tool.hidden` (built for 4 tools); the top-level module still dispatches by stack |
| Format after write | `import_sort.py`, `biome_format.py`, both called from `apply_write.py:17` | `Tool.format(paths)` |
| Run a stack's tool | `sys.executable -m <tool>` 13 sites; `uv run --project`; node's `pnpm exec` in `node_gate` | `Toolchain.argv(tool, at)`: the engine-out-of-lock seam, generic |
| Detection | `stack_manifests` ladder; `facts.py`; `frameworks/framework.py`; `profile.detect` | `Detector` per stack returning `Service` |

### 4.2 Generic things hiding inside stack code

| Thing | Where it hides | Move |
|---|---|---|
| Gate settings (`lint_paths`, `steps`, `preflight`, `release_gate`, `generated`) | `gate_py.gate()`: a Python-named module serves every stack's render (`render.py:154`, `images_gate`, `gate_test`) | kernel config, read from `.config/blueprint.toml` |
| Test units (`UnitConfig`, reads, lanes) | `gate_units.py`, `TestConfig.pytest_args` (`config.py:144-154`) | units are generic (C12 wants reads shared); only the runner argv is pytest |
| Size caps | `size.py` step reads `*.py`; `structure.py` has its own caps over a suffix table | one cap mechanism, suffix list from the stack |
| CLI flag knowledge | `concerns/stacks/cli_parse.py` (Python argparse/verb-cli parsing) feeds generic `facts.py` | Python stack; `facts` asks stacks for surface evidence |
| File walk and skip list | `model.walk`, `SKIP_DIRS`, `UNITY_CACHES` (`model.py:34-59`) | filesystem service; per-stack ignores come from stacks |
| Dated exemption | `exemption.py`: stdlib-only and clean | already generic. Use it for every record in 4.1 row 4 |

## 5. What you are not thinking about

1. **Folders are the encapsulation, and you have none.** The three contracts you want cannot be written against 120 sibling files without naming each one. Subpackages first, contracts second; otherwise each contract is a 20-name list that rots.
2. **The row is the wrong unit of ownership; the stack and the mechanism are.** Rows are filed by concern (`layout`, `gate`, `mise`), so a concern row has to know every stack (`layout.py` imports 6 tool modules). The stack-specific half of each such row should come from the stack: the row asks, the stack answers.
3. **The contract between engine and consumer is text.** Module paths, verb names and regexes over them are the real public interface, unversioned. Give rendered text one entry point (`blueprint step <name>`) and file moves become free. Without it A11 breaks pinned consumers.
4. **The engine-out-of-lock spike is the forcing function, and its first bead as written repeats the mistake.** `blueprint.app_env.python(repo)` is "the Python interpreter of the app", in generic code. The generic seam is "run tool T of stack S in its environment". Build that once; node gets it free; D2 (a repo with no Python) falls out.
5. **Three half-finished migrations coexist**: plugin manifests (data present and guarded, loader ignores it), tool adapters (4 of 13), config homes (`pyproject` and `.config/blueprint.toml` and "the two older places"). Each new item picks one at random. Finish or delete before adding.
6. **Parallel agents amplify central files.** `apply.py`, `status.py`, `__main__.py`, `concerns/__init__.py`, `config.py` are edited by most items. Seventy items across agents means seventy merges through five files. Self-registration (a row declares its fix, a verb declares its parser, a plugin lists its modules) removes the shared file, not just the coupling.
7. **`Context` is the hidden bus.** `notices`, `used_overrides`, `memo` and the read recorder let any row change what the runner reports. T7 (no silent fallback) and L1 (one event stream) both need a typed channel instead: a row returns findings and events; it does not append to lists on the context.
8. **Tests mirror the tangle.** Untested here: how many of the package's tests import across mechanisms. If a contract lands and tests reach through it, ruff `TID251` must carry the same rule for `tests/` (the repo already does this for consumer apps, `pyproject.toml:235`).
9. **Row ids are a public key** (overrides and waivers match on them). Renaming `stack.python-uv.*` to `stack.python.*` invalidates every consumer exception. Add id aliases to the kernel before any rename, or never rename.
10. **Blueprint does not eat its own standard.** No internal layers contract beyond the `concerns/` plugin guard, 120 files in one folder. A standard-setter that exempts itself teaches agents that the exemption is the norm.

## 6. Target architecture

Consistent with the owner decisions of 2026-12-17 (`tool-plugins.md`): three requirement layers (universal, language, framework), tools as adapters, plugin as packaging only.

Layers, top imports bottom only:

1. `blueprint.cli`: argparse and dispatch. Each verb module registers itself. Nothing imports it.
2. Mechanisms, independent of each other, each a subpackage with a small public `__init__`:
   - `audit` (runner, tally, report, exceptions table)
   - `write` (plan, apply, transaction, receipt, status)
   - `render` (compose parts from `StepPart`s, agent docs, hooks text)
   - `migrate` (shelf pin moves, upgrade steps, impact). Candidate to leave the package (bead `shelf-81y4.8`, E8)
   - `steps` (gate-time entry points; each imports only `kernel.io` and its own stack)
3. `blueprint.standard`: the rows that are universal (layout, gate shape, secrets, hooks, agents, release, exceptions). A row imports `kernel` and asks stacks through the registry; it never names a tool or a stack.
4. `blueprint.stacks.<language>` and `blueprint.frameworks.<name>`: one folder each, the only place that language's names appear. Contains its profile TOML, detector, layout rule, tool adapters, step parts, `.just` snippets, fixes, its own rows. Siblings never import each other.
5. `blueprint.kernel`: types (`Finding`, `Check`, `Service`, `Step`, `Tool`, `Exception_`, `Ratchet`), registries, config for `.config/blueprint.toml`, exception matching, the file walk, TOML helpers. Imports nothing above. Names no stack.

Public seams (the only things that cross a boundary):

| Seam | Shape | Replaces |
|---|---|---|
| `Stack` | `id`, `detect(repo) -> [Service]`, `layout(service) -> [problem]`, `tools -> [Tool]`, `steps(service) -> [Step]`, `toolchain.argv(tool, at)`, `rows() -> [Check]`, `suffixes`, `ignores` | `stack_manifests` ladder, `_STACKS`, `_kind`, `py_folder`, `node_gate.plan`, `sys.executable -m` |
| `Tool` | as designed in `tool-plugins.md` (`configs`, `pin`, `hidden`, `step`, `format`, `fix`) | the seven homes of 4.1 |
| `Check` with `fix=` | the row owns its fix; `write` iterates the registry | `apply._FIXES` |
| `Step` | one record for engine steps and the consumer's `[[step]]` | the six step shapes of 4.1 |
| `ExceptionRecord` | one parser, kinds fact, debt, disagreement | eight shapes of 4.1 |
| `Event` | typed run events returned by rows and mechanisms | `Context.notices`, `used_overrides` |
| Plugin manifest | lists modules; the loader reads it | `concerns/__init__.MODULES` |
| `blueprint step <name>` | the one command rendered text calls for engine-owned steps only. Stack tools (ruff, pyrefly, biome) stay rendered directly: render, never proxy (`tool-plugins.md`) | 13 `python -m blueprint.<module>` paths |

Where a new stack plugs in: one folder under `stacks/`, one manifest line. Acceptance test for the architecture: add a fake `stacks/go` in a test with a detector, one tool and one step; the diff outside that folder is empty.

## 7. Import-linter contracts

All `forbidden` or `layers`, scoped to `blueprint`, in the root `[tool.importlinter]`. Land each with today's breaks listed in `ignore_imports` (a shrink-only baseline: the repo's own ratchet idea applied to itself), then delete lines as refactors land.

Two choices, stated:
- "Protection is earned" (constitution) is about a package's consumer contract. These are architecture rules (ADR 0005), and each one below is earned by a measured break today. Still, do not land C11 to C13 as baselines of 26 to 33 ignores: a rule that is mostly exceptions teaches nothing. Land them when their seam exists.
- Subpackages inside `blueprint`, not new shelf packages, for audit, write, render, standard and stacks: one consumer, blueprint's own vocabulary (`tool-plugins.md` refuses the adapter protocol as a package for the same reason). Separate packages only where a second consumer or a different runtime exists: the gate-time steps (they run in consumer gates; `gate-runner-python` is the precedent, and the existing independence contract then guards them for free) and the migrator (bead `shelf-81y4.8`).

| # | Contract | Today | Needs |
|---|---|---|---|
| C1 | `blueprint` never imports `gate_runner`, `gate_runner_python` (and the reverse) | passes; already held by the independence contract (`pyproject.toml:712`, no declared edge between them) | nothing |
| C2 | audit modules never import write modules or `__main__` | passes (static) | add now |
| C3 | nothing imports `blueprint.__main__` | 2 breaks | S: move `known_flags`, `testing.main`. Simulated green |
| C4 | kernel never imports rows | 2 breaks | S: `facts.py:19-20` inversion. Simulated green (with `testing.py` out of the kernel) |
| C5 | `tools/` imports only `tools/` and kernel types | 5 breaks | S: move `config_at` (simulated: 1 left, `pyrefly -> stdlib_shadow`) |
| C6 | gate steps never import rows, audit, write, render, migrator | 4 direct, 19 chains | rows half simulated green after C4; the rest leaves 3 direct (`owner_card` x2, `snippets`) |
| C7 | rows never import write, cli, audit runner, migrator | 7 breaks | write/cli half simulated green; 4 left: `audit_clone`, `shelf_sources`, `import_moves`, `import_survey` |
| C8 | rows never import render | 41 | simulated: 8 left after three readers move to the kernel; those 8 are M |
| C9 | render never imports rows; audit never imports render | 2 direct | S |
| C10 | Python steps and node steps are independent | 2 breaks | S: shared audit core out of `dep_audit` |
| C11 | generic mechanisms never import a stack's steps or tools | 26 breaks | L: needs the `Stack` seam |
| C12 | `layers`: cli > mechanisms > standard > stacks > kernel, mechanisms independent, stacks independent (`exhaustive = true`) | cannot be written | L: needs the folders |
| C13 | generic rows never import a tool module | 33 breaks | L: needs `Tool` bindings |

Also: an `any-arch` scan rule (the repo has `tools/scan_rules`) that fails on a stack or tool name literal outside `stacks/`, with exact-count baselines per file. Import contracts cannot see `if stack == "node"`; this can. `tool-plugins.md` proposed the same guard.

## 8. Ranked refactors

| Rank | Refactor | Size | Why this rank |
|---:|---|---|---|
| 1 | Land C2 to C10 with baselines, plus the literal-count scan rule | S | stops the next 70 items adding edges; costs a day; nothing else moves |
| 2 | Clean the kernel: `facts` stops importing rows; `config.manifest` stops importing `model`; split `model.py` into types, registry, walk | M | unlocks C4, C6, C9; a step like `dep_audit` stops loading 19 engine modules for two helpers |
| 3 | Rows own their fix (`Check(fix=...)`); delete `apply._FIXES`; loader reads plugin manifests, delete `concerns/__init__.MODULES` | M | removes the rows+write co-change (30 commits) and two of the five shared files |
| 4 | `Toolchain.argv(tool, at)` as the engine-out-of-lock seam, instead of `app_env.python` | S | the 13 call sites are being edited anyway by bead `.221.22`; do it generic the first time |
| 5 | One `Step` record; render composes a list; `gate_py.gate()` settings move to kernel config and to `.config/blueprint.toml` | M | T8 lands on it; removes `render.py` ladders; fixes finding 4 |
| 6 | `Stack` seam with `detect`, `layout`, `suffixes`; `Service` replaces the six root-folder helpers; delete `Context.py_folder` | L | T5 lands on it; new-stack cost drops from about 25 files to 1 folder |
| 7 | Folders: move the flat files into `kernel/`, `audit/`, `write/`, `render/`, `migrate/`, `steps/`, `stacks/<s>/`; add C12 | L, mechanical | needs `blueprint step <name>` first so module paths stop being public |
| 8 | Finish tool adapters for the remaining 9 tools; rows read bindings; add C13 | L | the design exists; do it per tool as each is touched |
| 9 | One `ExceptionRecord` writer shape (finish T4's other half) | M | before B3 enforcement, or eight shapes get eight confirmation rules |
| 10 | Typed `Event` channel instead of `Context.notices` | M | with L1; T7 can start without it but cannot finish |
| 11 | Split the migrator out as its own package | L | lowest: 18 commits in ten tags, already loosely coupled (2 edges into write) |

## 9. In-flight items: order and risk

| Item | Built on today's shape it will | Must come first |
|---|---|---|
| T4 exceptions (closed, PR 586) | already landed as a reader over the eight shapes; the split into fact, debt, disagreement lives in `exceptions_table.py`, not in the config model | refactor 9 before B3 turns `layout.exceptions-confirmed` on |
| T5 layout rows (`.221.5`, `.208`) | add a third `_x_layout` and a ratchet branch inside `structure.py`, and one more `kind ==` | refactor 6's `layout` and `suffixes` part (can be cut to S: a `LAYOUTS` table keyed by language, each entry in its stack's file), and reuse `ratchet.py`, not a new counter |
| Engine out of lock `.221.22` (call sites) | plant `app_env.python` in generic code at 13 sites | refactor 4. Same effort, right shape |
| `.221.23` (render targets) | add a second regex pass next to `_in_python_folder` | refactor 5's `Step` record with an explicit `env: engine or stack` field; the rewrite functions are deleted, not extended |
| `.221.25`, `.221.26` (workspace-init, engine rows) | `layout.no-stray-pyproject` learns one more special folder; new `engine.*` rows | fine after C7; put the engine folder in kernel config, not in the row |
| `.221.24` meta-package | none; it is packaging | independent. Do early: it also fixes the undeclared `any-knowledge` dependency (`template.py:28`) |
| T7 no silent fallback (`.221.7`) | add more `ctx.notices.append` strings and a `--json` printer per verb | first slice (D4, exit code and stderr) is safe now. A13 and L2 want refactor 10, or the JSON becomes a fourth report format |
| T8 declared step (`.221.8`) | add a seventh step shape (`[[step]]`) beside `Generated`, `settings.steps`, node plan, images, workflows, guards, and a new branch in `render._parts` | refactor 5. This is the item most damaged by going first |
| A11 extraction pass | move files and break rendered module paths in pinned consumers | `blueprint step <name>` (part of refactor 7) |
| E4 stack census (go, rust) | reveal the 25-file cost | refactor 6 |
| Release tooling (T1 replay, A5) | `tools/release_blueprint`, `tools/blueprint_fitness`, `tools/preset_refresh`, `tools/test_budget` import engine module paths (`blueprint.release_inventory`, `blueprint.concerns.stacks.stack`, `blueprint.preset`, `blueprint.concerns.python.pytest_temp`) | refactor 7 must move them in the same change; new release tools should import a public name, not a file path |

Order I would hold: refactor 1 this week (contracts as ratchets); refactors 2, 3, 4 before the engine-out-of-lock beads; refactor 5 before T8; the `layout` slice of 6 inside T5. Everything else rides the item that touches it.

## 10. Not verified

- The grouping in 2.1 is mine. A different split moves the matrix and co-change numbers; the kernel importing rows, `_FIXES`, the stack ladders and the per-file churn ranking do not depend on it.
- Co-change counts files by top-level name; a commit that only touched tests is not counted.
- I did not read the 32.7k lines of tests, the `tools/` release scripts (`consumer_replay`, `corpus_diff`, `consumer_smoke`) or how they import the engine.
- "27 files carry node logic" is an `rg` over `node_gate`, `"node"`, `stack == "node"`; a few are one-line mentions.
- How node was originally added (git history) was not traced; the footprint is today's.
- Whether import-linter's own run agrees edge for edge with the grimp search was not run (`lint-imports` needs a config change; I changed none). Same engine, so expect agreement.
- Simulations remove or reclassify edges in the graph; they do not prove the code change is small.
- I read the index lines of ADRs 0004, 0018, 0024, 0026, 0042, 0043 and the opening of `docs/doctrine.md`, not every body.
- Sizes (S, M, L) are estimates from reading, not from a spike.
