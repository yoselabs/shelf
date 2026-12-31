---
id: 0035
title: Tool config lives in .config/, caches in .cache/, deploy files in deploy/
statement: Tool config lives in .config/ and caches in .cache/; Dockerfiles, ignores and smoke tests live with their service; deploy/ holds shared deployment files and ownerless images.
concerns: [gate, packaging]
status: accepted
decided_by: owner
updated: 2026-12-31
distilled_into: N/A — self-enforcing via the blueprint audit row layout.root-files-in-config and the flags the rendered recipes pass
---

# 0035 — Tool config lives in `.config/`

Owner decision 2026-11-28 (bead shelf-mkfd). Extends ADR 0034: the root holds repo-level files only.

## Decision

A tool's config file or folder moves out of the repo root, **unless** one of three holds (the exception test):

1. **Cannot**: the tool reads no other location and has no flag or environment variable for one.
2. **Breaks**: moving makes the tool misbehave (it finds nothing, or finds a different file).
3. **IDE or ecosystem file**: an editor, a package manager or the language ecosystem discovers it at the root (`package.json`, `pyproject.toml`, `uv.lock`, `justfile`, `.python-version`, lockfiles, `.gitignore`, `.gitattributes`, agent folders).

Where it goes:

| what | where |
|---|---|
| tool config files | `.config/<tool>.<ext>` |
| tool caches (every cache and data file a run writes) | `.cache/<tool>` (one ignored folder) |
| Dockerfile, Dockerfile-specific ignore and smoke.sh | the service's folder, including the root when it is the service |
| shared Compose topology, backups and images belonging to no service | `deploy/` |
| infrastructure as code (Terraform, Pulumi) | `infra/` |

**The row** `layout.root-files-in-config` (waivable, ADR 0018) lists the root files that could move with the exact `git mv`, and the cache settings still at a tool default with the exact setting. It judges **only what the engine reads in the new place too**: a file a repo cannot move never fails it. Rendered recipes and the secret scan pass the flag when the file is in `.config/` (`hadolint -c`, `yamlfmt -conf`, `dclint -c`, `gitleaks --config`); `lint-imports --cache-dir` and `HYPOTHESIS_STORAGE_DIRECTORY` always point at `.cache/`.

**Rollout:** the pin (ADR 0018). A repo on an older pin is unaffected; at the bump it moves or waives.

## Measurements (2026-11-28, each tool run for real from a scratch repo)

| candidate | tool | finds it in the new place with no flag? | flag or env that works | editor discovery risk | verdict |
|---|---|---|---|---|---|
| `.gitleaks.toml` | gitleaks 8.30.1 | no (reads root only; `dir .` found 0 leaks) | `-c/--config`, `GITLEAKS_CONFIG` (both found the rule) | none: no editor reads it | moves to `.config/gitleaks.toml` |
| `.hadolint.yaml` | hadolint | no (`.config/` ignored: DL3018 still raised) | `-c/--config` (DL3018 ignored as configured) | untested: the VS Code extension needs its own config-path setting | moves to `.config/hadolint.yaml` |
| `.yamlfmt.yaml` | yamlfmt 0.21.0 | no (indent 4 ignored) | `-conf` (indent 4 applied) | YAML editor extensions: none read it | moves to `.config/yamlfmt.yaml` |
| `.dclintrc` | dclint 3.1.0 | yes for `.config/dclintrc.json` (cosmiconfig search found it) | `-c/--config` (rule off as configured; a missing file is an error, not a silent pass) | none | moves to `.config/dclintrc.json` (pass `-c` anyway) |
| `typos.toml` | typos | no (a misspelling still flagged with `.config/typos.toml` present) | `-c/--config` (clean) | typos VS Code extension has its own config setting | moves to `.config/typos.toml` |
| `.pre-commit-config.yaml` | prek 0.5.5 | no (error: no config found) | `-c/--config`; `prek install -c` bakes `--config=` into every hook shim | none | moves to `.config/pre-commit-config.yaml` (done 2026-11-30: engine reads `.config/` first, the root second; hooks installed with `prek install -c .config/pre-commit-config.yaml`) |
| `mise.toml`, `mise.lock` | mise 2026.10.8 | yes (`.config/mise.toml` is in mise's search path). **The lock lands beside it:** `mise lock` wrote `.config/mise.lock`; `mise install --locked` passed with it there, failed (`not in the lockfile`) with no lock, and failed with the lock left at the root: a lock is read only beside its config, so the two move together | none needed | none | moves to `.config/mise.toml` and `.config/mise.lock` (done 2026-11-30; the engine reads `.config/` first, the root second) |
| `gate-inputs.toml` | gate-runner (ours) | n/a: ours | the reader names the path | none | moves to `.config/gate-inputs.toml` (**done 2026-11-30**: gate-runner and the blueprint read `.config/` first, the root second while repos on older pins move) |
| `.blueprint/` | ours | n/a: `import '.blueprint/*.just'` is a path in the justfile | the justfile import | none | **moved to `.config/blueprint/` 2026-11-30** (render writes only the new folder; guard, drift and audit read it first and the old one second, while repos on older pins move; row `layout.blueprint-parts-in-config`) |
| `.ruff_cache` | ruff 0.17.2 | n/a | `[tool.ruff] cache-dir`, `RUFF_CACHE_DIR` (cache under `.cache/ruff`, none at root) | none | moves (row judges `cache-dir`) |
| `.pytest_cache` | pytest | n/a | `[tool.pytest.ini_options] cache_dir` works, but with `-p no:cacheprovider` (the gate's own runs) the option is unknown: `PytestConfigWarning`, an error under `filterwarnings = ["error"]` (measured in the shelf gate) | none | **stays** (exception b); the row does not judge it |
| `.coverage` | coverage | n/a | `[tool.coverage.run] data_file`, `COVERAGE_FILE` | none | moves (row judges `data_file`) |
| `.hypothesis` | hypothesis 6.165 | n/a | `HYPOTHESIS_STORAGE_DIRECTORY` (no settings key) | none | moves (rendered `export` in `.config/blueprint/python.just`) |
| `.import_linter_cache` | import-linter | n/a | `lint-imports --cache-dir` (no config key) | none | moves (rendered recipe passes it) |
| `justfile` | just | **no**: `just a` → "no justfile found"; works only with `--justfile` in every call | `--justfile` | editors and `just` itself discover the root file | **stays** (exception 3 and 2) |
| `Dockerfile`, `compose.yml` | docker | n/a: `-f deploy/compose.yml` and `build -f deploy/Dockerfile` both ran (compose `config` printed project `deploy`; `build --check`: no warnings) | `-f` in every call | VS Code Docker extension finds `**/Dockerfile` and `**/compose*.yml` in subfolders | paths work in either folder; Dockerfiles now live beside their service, shared Compose in `deploy/` (owner clarification 2026-12-31) |

dockerfmt and the `images` step's BuildKit `--check` take the file path as an argument, so they follow the folder. dclint, hadolint and yamlfmt take their config by flag, as above. Not measurable here: the VS Code extensions (no editor in the measurement); their risk is stated from the extension settings, marked untested.

## One config per tool (owner, 2026-11-28)

"We don't want copies of the same configuration file over a multi-folder repo; if we have rules, they apply to everything; define a config once."

- A tool's config is defined **once per repo**: a cross-cutting repo tool in `.config/` (the rendered recipe passes the flag; the justfile is the one place that names which config applies), a per-language tool in that project's manifest.
- A project that differs **extends** the shared base and carries only the delta.
- The row `layout.one-config-per-tool` (waivable, ADR 0018) flags one tool configured in two folders with the same settings (at least 70% of the settings equal, at least 3 settings each), reports the pair and names the extend mechanism, or says `cannot extend: waive`. A file that already extends is a delta, not a copy.

| tool | extends a base? |
|---|---|
| ruff | yes: `extend = "<path>"` (ruff.toml or `[tool.ruff]`) |
| tsconfig, biome, eslint (`.eslintrc.json`) | yes: `"extends"` |
| gitleaks | yes: `[extend] path` |
| hadolint, yamlfmt, dclint, typos, prettier | not verified; the row treats them as `cannot extend: waive` (prettier shares by package reference) |

**Corpus (42 repos): 0 repos have the duplication at the 70% line.** 4 repos define one tool twice; the closest pair is 62% (fullstack-web-typescript-wasp), the rest 19% and below. The row is a guard, not a current failure.

## Where Dockerfile and compose go: `deploy/` or `docker/`

Research pass (21 well-known repos, 2026-11-28, indicative): compose at the root in about 11, in `docker/` in about 6 (immich, supabase, n8n, documenso), in `deploy/` in 3 (cal.com, appsmith, plane; there it holds several deploy targets or only scripts), `infra/` in none. The owner chose `deploy/` for shared runtime topology and ownerless images, `infra/` for IaC, and service folders for service Dockerfiles. Research counts do not decide placement.

## Where the measurements confirm or contradict the research

- **Confirmed:** only mise finds `.config/` by itself (dclint also finds `.config/dclintrc.json`, which the research did not list); gitleaks, typos, prek, hadolint and yamlfmt need a flag; `just` finds no justfile outside the root.
- **Contradicted:** "do not support it" for those five tools. Each worked with its flag in a real run; the cost is a flag in every recipe and hook that runs the tool, and the audit remedy says so.
- **Not measured:** editor extensions, and `docker/` discovery beyond `-f`.

## `deploy/` holds shared deployment files

A Dockerfile, its Dockerfile-specific ignore and `smoke.sh` live beside the service that runs. Copying built frontend pages
does not make a backend image a shared image: it lives in `backend/`. A frontend gets its own files only when released
separately. When the root is the service, all three files live at the root. A repo with no shared deployment files has no
`deploy/`. Compose files covering several services, backups and images with no owner service stay in `deploy/`. One delivery
pipeline per repo stays in `.github/workflows`.

- **Ownership:** application COPY/ADD and bind-mount sources identify the project. Workspace roots are excluded; a project
  contributing only `dist`, `build` or `out` is excluded when another candidate remains. Ambiguous ownership is reported.
- **Build context:** independent of placement. Resolve a Compose build naming the Dockerfile first, then the recorded
  image context, then source paths (legacy `deploy/` defaults to the root). The gate and image approval share this resolver.
- **Apply:** every apply moves an unambiguously owned image beside its service, preserves context, relocates ignore and
  unshared smoke files, and rewrites operational references. Compose builds are checked before moving. Collisions and
  path-scoped owner approvals block a move; approval paths require a new `blueprint image yes` or `blueprint exception yes`.
- **The row** `layout.root-files-in-config` names `blueprint apply` for misplaced service images and reports a root image
  without a clear owner in a multi-project repo. Ownerless images in `deploy/` pass. Compose keeps its existing placement rule.

## Rejected

- **Moving `justfile`, `mise.toml`-class pin files to be flag-driven everywhere**: `just` finds no justfile outside the root without `--justfile` on every call (measured); an editor integration file is exception 3.
- **A row that lists every candidate before the engine follows it**: a repo would be failed for a move that breaks the gate. The row grows with the engine, one source of truth: `MOVABLE` in `concerns/layout/root_files.py`.
- **A compat shim that reads both places forever**: the engine reads `.config/` first and the root second only while repos on older pins move.

## Follow-ups (not in this change)

Engine support, then add each to the row: none left. Done 2026-11-30: the hook config (`prek -c`), `gate-inputs.toml`, `mise.toml` / `mise.lock`, `.blueprint/` and `deploy/` for Dockerfile and compose.

## History

- 2026-12-31: owner clarified service ownership after a2kay and Let It Brr: a backend image stays beside the backend even
  when it copies frontend output. Replaced placement by build-context breadth with placement by the running service;
  `deploy/` retains shared topology and ownerless images. Apply migrates existing repos without rewriting approvals.
- 2026-11-30: `mise.toml` and `mise.lock` move to `.config/` (shelf-ossx): pins, render, tests and recipes read the new place first and the root second; `MOVABLE` lists both; the shelf's own files moved.
- 2026-11-28: decided by the owner; measured; shelf's own root moved (`.gitleaks.toml`, the five caches).
- 2026-11-30: `deploy/` (not `docker/`) decided by the owner; engine and row follow. Shelf has no Dockerfile or compose file of its own to move.
- 2026-11-30: `.blueprint/` moved to `.config/blueprint/` (bead shelf-ossx). The row `layout.blueprint-parts-in-config` (waivable) fails a repo still on the old folder and names the `git mv` and the justfile import edit; `blueprint gate render` does both.
- 2026-11-30: the hook config moved (bead shelf-ossx): readers, `blueprint init`, the `MOVABLE` row and `gate.hooks-installed` (a shim without `--config=` fails; the remedy is `prek install -c .config/pre-commit-config.yaml` in every existing clone) follow it.
