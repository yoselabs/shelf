# The linter reference — how this repo stays clean, and how yours inherits it

The shelf's quality bar is a **config-preset** (ADR 0004): the toolchain below is configured in
`pyproject.toml` + driven by `just` ([ADR 0023](adr/0023-the-gate-runner-is-just.md)), and a new project inherits it by **copying** the blocks and owning
the copy. No CLI, no runtime dependency, no cage. This file is the reference to converge toward.

The one rule that never bends: **`just check` is green over the WHOLE repo — no carve-outs** (AGENTS.md §1).

## The toolchain — one tool, one job

| Tool | Job | Where configured | In the gate? |
|------|-----|------------------|:---:|
| **ruff check** | lint — a broad, curated rule set (correctness, security, docs, dead code, exceptions, typing) | `[tool.ruff.lint]` | ✅ |
| **ruff format** | formatting — the single formatter; no bikeshedding | `[tool.ruff]` | ✅ |
| **pyrefly** | type checking; `preset = "strict"` plus correctness opt-ins, every severity spelled `"error"` so nothing lands in a warning tail | `[tool.pyrefly]` | ✅ |
| **codespell** | typos in code, docstrings, and docs | `[tool.codespell]` | ✅ |
| **deptry** | dependency hygiene per package — unused / missing / transitive | `just deps` (per-pkg) | ✅ |
| **pytest + coverage** | tests + a coverage floor that guards against regression | `[tool.pytest…]`, `[tool.coverage…]` | ✅ |

Run the whole thing with `just check`. Individual targets: `just lint typecheck spell deps test`
(and `just format`, `just cov` for a human coverage view).

## Size caps

The shared preset's `[tool.shelf-size]` table in `pyproject.toml` sets **400 SLOC per
code file, 80 per function, 800 per test file**. Onboarding copies this table for
consumers to read; `just preset` checks it for drift.

Counting matches task-loop's `python/tests/rules/gate_rules.py`: count the distinct physical
source lines spanned by tokens other than comments, newlines, indentation, encoding
and end markers, then remove every line spanned by module, class and function
docstrings. Blank and comment-only lines do not count; docstrings count **zero**
(not one statement). Other multiline strings count every spanned line. Function
sizes include the definition, decorators and nested definitions; repeated qualified
names use their maximum size. Data files (YAML, XML, JSON, generated output) are outside.

`python/tests/test_size_caps.py` enforces Python files in `python/*/src`, `tools`, root
`tests` and package tests selected against the upstream merge-base by `gate-runner changed`
(including staged, unstaged and untracked files). With no base it checks everything.
Existing oversized files must comply when changed; there is no exceptions list or
ratchet file. This changed-file scope also applies when the test runs in `check-all`.

## Why the ruff config looks the way it does

- **Curated-broad, not `ALL`.** An explicit, grouped `select` reads as a *reference* — it teaches the
  convention — and does not silently break when a ruff upgrade adds a rule. Every family is grouped and
  commented in `pyproject.toml`; every `ignore` states its reason.
- **The strict families that matter for "no chaos":** `S` (security/bandit), `ERA` (no commented-out
  code — *leave it smaller*, constitution III/VIII), `EM`/`TRY`/`BLE` (clean exceptions, no blind
  catches), `ANN` (everything typed), `C90` (complexity ceiling), `PTH` (pathlib), `FBT` (no boolean
  traps), `TC` (typing-only imports).
- **`D` (pydocstyle) is deliberately absent**, since 2026-09-12. Docstrings here are written where
  they carry a decision — why a thing exists, what breaks without it — and most of this repo's do.
  Mandating one on every public name produces the other kind: a restatement of the signature that
  ages into a lie. a2kay measured 379 findings, 110 of them on methods whose name already said it.
  The docstrings already written stay; they are no longer enforced.
- **Tests get a lighter bar** (per-file-ignores): asserts allowed, magic numbers fine, fake tokens,
  a boolean bound positionally, and reaching into the private of the thing under test. One list,
  shared verbatim with every consumer — a test's relaxations are not repo-shaped.
- **Every suppression is honest.** `# noqa` requires a reason; the only one in the tree today is the
  deliberate multi-engine fallback in `convert-md` (`BLE001`).
- **`TC` and pydantic — the one autofix that can break working code.** `TC`'s fix moves a type-only
  import under `TYPE_CHECKING`, which is correct for anything the runtime never evaluates. A pydantic
  model **does** evaluate its field annotations at runtime, so a moved import leaves it unable to
  resolve them, and the failure is silent until something instantiates the model. No package here trips
  it today, but five packages here declare pydantic, so the exposure is one annotation away. The
  guard is now set rather than documented:

  ```toml
  [tool.ruff.lint.flake8-type-checking]
  runtime-evaluated-base-classes = ["pydantic.BaseModel"]
  ```

  Set it *before* running `ruff --fix --unsafe-fixes`, never after. a2kay hit this while adopting
  `TC` across ~170 sites (2026-09-12) and configured around it first; the same sweep with the guard
  missing would have moved pydantic imports in its verb-response models.

## Why the pyrefly config looks the way it does

- **`preset = "strict"`, not `default`.** Strict is the annotation-completeness level: no
  bare `dict`/`tuple`, no unannotated parameter, no untyped empty container, `@override`
  required. It is the strictest preset that is still about TYPES; `all` is a style sweep.
- **Six correctness opt-ins on top**, each a defect class rather than a house style:
  `deprecated`, `untyped-import`, `unnecessary-type-conversion`, `unannotated-return`,
  both `no-any-return` kinds, plus `unused-ignore` / `unused-type-ignore` so a stale
  suppression fails the build instead of quietly outliving what it suppressed.
- **Severity is spelled `"error"`, never `= true`.** `true` means *this kind's default
  severity*, and several default to `warn` — set that way they are found, printed as
  "N warnings not shown", and never counted. A run must end at `0 errors` with no tail.
- **Tests get the lighter bar**, the same way they do in ruff's per-file-ignores: the
  `implicit-any-*` family and `unannotated-return` are off under `python/*/tests/`. A
  fixture `lambda` carries its meaning in the assertion around it. Everything about
  whether the code under test is *called correctly* stays on, which is most of the value.
- **Only the FIRST matching `sub-config` applies.** A narrower block must repeat what it
  shadows — the `any-browser` and `plugin-surface` test blocks each restate the light bar.
- **`ty` ran here until 2026-09-12.** The swap was adopted on a2kay's evidence: at this
  same preset, pyrefly found seven defects in a2kay that `ty` reported clean, including a
  protocol no frozen dataclass could satisfy and a type divergence that crashed two
  scheduled jobs. No package `src/` in this repo had a finding.

## The coverage floor

Set *just below* current total coverage (65% vs 68% today). It is a **regression guard, not a vanity
number** — the substrate adapters (docling / torch / subprocess) are legitimately hard to unit-test.
Raise the floor as real coverage climbs; never lower it to make a red build green.

## How a consumer inherits this (the onboarding copy)

When onboarding a project (`consuming-the-shelf.md`), copy from this repo:

1. The `[tool.ruff]`, `[tool.ruff.lint]`, `[tool.codespell]`, `[tool.coverage.*]`, `[tool.shelf-size]` blocks from
   `pyproject.toml`, and each package's `[tool.deptry]` if it needs ignores. `[tool.pyrefly]` and
   `[tool.pytest.ini_options]` are generated for the consumer: the strict preset, the same error
   severities and the lighter test bar, without the shelf's own paths.
2. The justfile is **rendered, not copied** ([ADR 0029](adr/0029-the-justfile-imports-blueprint-rendered-parts.md)): `uv run blueprint gate render`
   writes `.config/blueprint/base.just` (`check guard preset render blueprint tools` ...) and one part per stack (python: `lint format typecheck
   spell deps test cov sync`; shell: `scripts`), and your `justfile` keeps `set allow-duplicate-recipes` plus an `import` per part and owns
   the rest. A recipe you define replaces the rendered one of the same name; `check-extra` runs one more thing in the gate. `just render`
   (a step of `check`) fails on any difference from what the blueprint renders. `blueprint apply` writes the parts and the preset
   tables, so no recipe is copied and no shelf clone is needed. `test` is `uv run blueprint gate test`: the tests the change
   reaches through `gate-runner` and the `gate-runner-python` adapter (a repo with no `python/*` runs its whole suite as one unit), no
   coverage floor; `just cov` measures. Pin the runner with `uv add --dev rust-just` and run it as `uv run just check`. `guard` is what
   actually enforces the no-committed-local-shelf-source rule; the pre-commit hook is fast feedback, not enforcement (a hook is
   per-clone and any tool claiming `core.hooksPath` can disable it silently). `blueprint apply` re-runs any time, idempotently
   (it writes only what is missing); it is not a `check` prerequisite.
3. The `dev` dependency-group (pytest, pytest-cov, ruff, pyrefly, codespell, deptry).

Then **own it**: override any rule your project genuinely needs to, on purpose. Divergence is a local
choice, visible in your own `pyproject`. The shelf is the baseline you converge back toward, not a lock.

### Making the divergence actually visible — `just preset`

"Visible" was the word ADR 0004 used, and for a year nothing made it so. The onboarding copy
(`blueprint apply`) is append-only by design: it never opens a table a consumer already
owns, so it reports *"already current"* for a repo missing two whole rule families. Ten repos here
reached ten rule sets without anyone deciding to.

`blueprint gate preset`, wired as `just preset` and copied verbatim like `guard`, compares three axes
— `[tool.ruff.lint] select`/`ignore`, and `[tool.pyrefly.errors]` (the justfile is rendered and has its own check, `blueprint gate render --check`) — plus the ruff and
pyrefly versions both `uv.lock` files hold and the shared size-cap table (one config under another ruff is another rule set: a2kay's ruff 0.17 raised
30 findings the shelf's 0.15 does not), against the snapshot of the shelf's own config packaged in `blueprint` (`preset.toml`, regenerated with `python/tools/preset_refresh/preset_refresh.py`, a test fails when stale), and fails on any difference the consumer has not declared in its own:

```toml
[tool.shelf-preset]
ruff-select-omitted = []
pyrefly-errors-extra = ["unknown-argument-type"]  # reflective verb dispatch, a2kay only
linter-versions-differ = ["ruff"]                 # trying a newer ruff ahead of the shelf
```

An empty list means "identical here". The tool never edits, never proposes a value, and takes no side
about which repo is right — a declared difference passes, exactly as 0004 intends. It only refuses to
let one happen by accident.

Not compared: `per-file-ignores` keys and `sub-config` matches. Those are paths, and a consumer's tree
is not this one's. A check that fails on every consumer forever teaches everyone to ignore it.

## Stdlib shadowing (`just stdlib-shadow`, in `check` and `check-all`)

Python puts the running script's folder ahead of the standard library on `sys.path`, so a tracked `queue.py` in `scripts/` replaces
`queue` for every script run from there (a consumer repo: 729 jobs failed with `module 'queue' has no attribute 'SimpleQueue'`; a
`profile.py` shadows what `cProfile` imports). `blueprint.stdlib_shadow` (a rendered blueprint step, every Python repo gets it) fails on any `*.py` file or package folder whose name is in
`sys.stdlib_module_names`, in a folder that can be first on the path: the repo root, `scripts/`, `python/tools/`, `bin/`, `src/`, `python/tests/`, `test/`,
or any folder holding a script (a `__main__` guard or a PEP 723 `# /// script` header). Inside a package (the folder or one above it has
`__init__.py`, e.g. `src/<pkg>/queue.py`) a name is imported through its package, so it is checked only when its own folder also holds a
directly runnable script: a `*.py` other than `__main__.py` with a `__main__` guard or a PEP 723 header (`python src/<pkg>/cli.py` puts
`src/<pkg>/` first on the path, so `queue.py` beside it shadows the standard library). A stdlib-named file that is itself that script
counts. `__main__.py` does not: `python -m <pkg>` leads with the working directory. A script in a sub-package does not count for its parent
folder. Exceptions go in
`.config/stdlib-shadow/allow.toml`, one reason per path; an entry without a reason, or for a path that no longer shadows, fails. The step is `stdlib-shadow`; its
inputs are the Python files and the allowlist (blueprint's default step inputs) ([ADR 0031](adr/0031-gate-steps-declare-their-inputs.md)).

## Architectural fitness rules (native, not OPA — ADR 0005)

Beyond ruff, the shelf enforces *architectural* rules as pure-stdlib pytest, reimplementing a2kit's Rego policies without dragging OPA in:

- **`python/tests/test_arch_rules.py`** (blocking, via `python/tools/arch_rules/arch_rules.py`): dependency **upper-bounds**;
  **body-duplication** within a package and across packages, **private-name-collision** within a package.
  Suppress with a reasoned entry in `python/tests/arch_allowlist.toml`; a cross-package duplicate has no entry,
  the only exit is to lift the shared body into one package (promote or evolve) or fix the check.

The import graph is enforced by **import-linter** (`just arch`, contracts in `[tool.importlinter]`): no
package imports a consumer app. Any shelf package may import another one it declares in its `pyproject.toml`;
the declared edges between packages stay acyclic (`python/tests/test_arch_rules.py`).
**Banned APIs** are ruff's `TID251` (`[tool.ruff.lint.flake8-tidy-imports.banned-api]`, a `msg` per entry);
the shelf bans the consumer apps there, which also covers `python/*/tests`. ADR 0005.

**Heavy and optional imports** are declared in the blueprint floor's
`[lint.flake8-tidy-imports].banned-module-level-imports`. Ruff's `TID253` requires these modules and their
submodules to be imported inside the functions that use them; imports under `TYPE_CHECKING` remain valid.
Ruff permits these local imports without `PLC0415` directives, and `RUF100` rejects the stale directives.
Other modules still obey `PLC0415`. Consumers inherit the list and cannot override it.

| rule class | enforcer | run by |
|---|---|---|
| import edges, layers, cycles | import-linter contracts in `pyproject.toml` | `just arch` |
| banned APIs and modules | ruff `TID251` banned-api | `just lint` |
| AST facts (RG001-RG004) | `python/tools/arch_rules/arch_rules.py` via `python/tests/test_arch_rules.py` | `just test` |

Still un-ported (add when a real violation appears): the `dict[str,Any]`-ban.
