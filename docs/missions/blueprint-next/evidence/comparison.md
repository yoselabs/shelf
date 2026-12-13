# Cross-repo Blueprint file comparison

Snapshot: 2026-12-13. All repository access was local and read-only; only this report was written. No network, installations, credential files, or Git mutations were used.

## Revisions and pins

| Repo | HEAD | Blueprint source pin | Engine version | State file actually tracked |
|---|---|---|---|---|
| a2kay | `74799311fc445a066f444d92059061acdf4abdf6` | `blueprint-v0.43.4` | `0.43.4` | `.config/blueprint.toml` |
| ogy | `2042c2139cef059f95ddc04e30773916c88e29a5` | `blueprint-v0.43.0` | `0.43.0` | `.config/blueprint.toml` |
| delegate | `89e17a16b4523d261bb561c70ac77b3fa207b0ac` | `any-agent-v0.33.0` | `0.43.7` | `docs/blueprint/blueprint.toml` |
| shelf | `1337c74f831e1e3576551d273cf3ef4c1ddb670d` | `current workspace` | `0.43.7` | `docs/blueprint/blueprint.toml` |

The delegate version is the result of the requested `git -C <shelf> show any-agent-v0.33.0:packages/blueprint/pyproject.toml`, not a version inferred from the tag name.

## Scope and classification rules

Membership comes from `git ls-files -z`; hashes cover the current bytes of those tracked files. The inventory includes every `.config/**` file, the requested tool configs at their actual root/stack paths, whole justfiles, hook/settings files under the four agent directories, all `docs/agents/*`, and only the Blueprint-managed AGENTS.md region (original marker lines and trailing newline included). No managed region means no AGENTS.md entry. `blueprint.toml [state]` is one logical filename with its physical path shown above; other paths are compared literally, so frontend/ui/console files remain separate entries.

The engine also emits `docs/adr/INDEX.md`, creates missing module `mod.just` wrappers, and can seed three preset tables in pyproject.toml. These are included: the pyproject entry concatenates the existing `[tool.ruff.lint]`, `[tool.pyrefly.errors]`, `[tool.shelf-size]` text regions in file order, stopping at the next table. Whole-file hashes are given separately for region entries. No tracked files exist at init.py’s six recipe-copy destinations in these repos. Shelf’s package sources, templates and test fixtures are inputs, not consumer copies, and are excluded. Unrelated catalog/blueprint.toml is not the repo state.

Not everything requested is renderer-owned: state, allowlists, tool locks and root justfile recipes contain repo-owned data. `init.py` explicitly preserves existing files. The “Hand-diverged” label means residual byte differences after the stated substitutions; it does not establish who edited a file or distinguish generator-version changes from edits.

Class priority: missing from any repo → present in some only; otherwise raw SHA256 equality → identical; otherwise SHA256 equality after substituting each repo’s own name and absolute root → substitution only; otherwise hand-diverged. Formatting, ordering, tool versions, and arbitrary stack paths are never normalized. Tables show 12-character SHA256 prefixes and line counts; the per-repo inventories retain all 64 hash characters. A dash means absent in the selected scope, not an empty file.

`.gitignore` has no Blueprint begin/end markers in any repo. Its full tracked bytes are compared to avoid inventing ownership boundaries; the shared Beads block and worktree patterns are examined separately below. Consequently broad “boilerplate inventory” totals include repo-owned text and generated lock/index data, not a claim that every line can be eliminated.

## Counts and line totals

| Class | Logical filenames/regions |
|---|---:|
| Identical in all | 2 |
| Identical modulo repo-name substitution | 0 |
| Hand-diverged | 7 |
| Present in some only | 68 |
| **Total** | **77** |

| Repo | Selected tracked files/regions | Total lines of boilerplate inventory | Mise locks/metadata lines (included) | ADR index lines (included) | Rendered AGENTS block + docs + .config/blueprint lines (included) |
|---|---:|---:|---:|---:|---:|
| a2kay | 46 | 3,036 | 915 | 130 | 1,198 |
| ogy | 39 | 2,162 | 494 | 0 | 1,106 |
| delegate | 29 | 4,041 | 3,566 | 0 | 0 |
| shelf | 34 | 4,727 | 3,083 | 72 | 915 |

Lines are `len(bytes.splitlines())`, including blank and comment lines, with selected regions counted once and unselected AGENTS.md/pyproject.toml text excluded. Each selected file contributes exactly one inventory entry in each repo; no file/region is double-counted.

## Identical in all

| Filename/region | a2kay SHA / lines | ogy SHA / lines | delegate SHA / lines | shelf SHA / lines | Holder comparison |
|---|---|---|---|---|---|
| `.codex/config.toml` | `d37497c32781` / 2 | `d37497c32781` / 2 | `d37497c32781` / 2 | `d37497c32781` / 2 | byte-identical among holders |
| `.codex/hooks.json` | `c4221cf355ce` / 51 | `c4221cf355ce` / 51 | `c4221cf355ce` / 51 | `c4221cf355ce` / 51 | byte-identical among holders |

## Identical modulo repo-name substitution

| Filename/region | a2kay SHA / lines | ogy SHA / lines | delegate SHA / lines | shelf SHA / lines | Holder comparison |
|---|---|---|---|---|---|
| None | — | — | — | — | — |

## Hand-diverged

| Filename/region | a2kay SHA / lines | ogy SHA / lines | delegate SHA / lines | shelf SHA / lines | Holder comparison |
|---|---|---|---|---|---|
| `.claude/settings.json` | `e70b17373a80` / 39 | `09a5a056a2f8` / 34 | `ea1548860139` / 28 | `e70b17373a80` / 39 | residual content differences among holders |
| `.config/mise.lock` | `e4134969cded` / 608 | `5f89d272db06` / 494 | `1036f06658f7` / 630 | `9ce89e5012ae` / 3083 | residual content differences among holders |
| `.config/mise.toml` | `02febb17dd46` / 24 | `084228476a10` / 16 | `fa35cb41928b` / 26 | `e99e061be43c` / 15 | residual content differences among holders |
| `.config/pre-commit-config.yaml` | `0bb47a047903` / 146 | `927d3c96e9bd` / 146 | `2b71d1a60198` / 118 | `1246e6968208` / 95 | residual content differences among holders |
| `.gitignore` | `7a5df9c7e263` / 58 | `6d037130d35a` / 20 | `184ae4a5f0ab` / 28 | `0604f52b2121` / 32 | residual content differences among holders |
| `blueprint.toml [state]` | `bf76c245bf81` / 126 | `84214b242025` / 43 | `1c897c9718c0` / 89 | `b46d5a5d72d6` / 37 | residual content differences among holders |
| `justfile` | `7144fb13c106` / 116 | `eb0b8405ebc7` / 90 | `561ab0e99801` / 68 | `9ed92755fffc` / 89 | residual content differences among holders |

## Present in some only

| Filename/region | a2kay SHA / lines | ogy SHA / lines | delegate SHA / lines | shelf SHA / lines | Holder comparison |
|---|---|---|---|---|---|
| `.config/blind-spots/allow.toml` | — | `a03ce96d5100` / 3 | — | — | single holder; no cross-repo comparison |
| `.config/blueprint/base.just` | `437949b0a8e3` / 111 | `954c35b08b44` / 97 | — | `d2fbc46a5e65` / 110 | residual content differences among holders |
| `.config/blueprint/generated.just` | `5e42805850f3` / 13 | — | — | — | single holder; no cross-repo comparison |
| `.config/blueprint/guards.just` | `3683af36d309` / 12 | `a52b5d22b20e` / 7 | — | `07c055d1dbbb` / 12 | residual content differences among holders |
| `.config/blueprint/images.just` | `ea5a0e7f76b8` / 22 | — | — | — | single holder; no cross-repo comparison |
| `.config/blueprint/modules/frontend.just` | `34253e5829a8` / 89 | — | — | — | single holder; no cross-repo comparison |
| `.config/blueprint/modules/ui.just` | — | `a1240e69ce4f` / 89 | — | — | single holder; no cross-repo comparison |
| `.config/blueprint/node.just` | `4f53b7b831f0` / 3 | `f159bd6e6e66` / 3 | — | — | residual content differences among holders |
| `.config/blueprint/python.just` | `6b4347add554` / 119 | `8bffaadd9f95` / 93 | — | `22cd90fcfb75` / 105 | residual content differences among holders |
| `.config/blueprint/shell.just` | `3dd1db023090` / 16 | `d3cbcc175d95` / 12 | — | — | residual content differences among holders |
| `.config/blueprint/step-inputs.toml` | `b53225094175` / 29 | `10b203006661` / 28 | — | `1e31a39cc153` / 20 | residual content differences among holders |
| `.config/blueprint/workflows.just` | `f7be82d70e5d` / 11 | — | — | — | single holder; no cross-repo comparison |
| `.config/corpus-diff/corpus.toml` | — | — | — | `406d760b2b5b` / 10 | single holder; no cross-repo comparison |
| `.config/dclintrc.json` | `822f6ec84465` / 3 | — | — | — | single holder; no cross-repo comparison |
| `.config/dep-audit/exceptions.toml` | — | — | — | `3a972e641686` / 115 | single holder; no cross-repo comparison |
| `.config/gate-inputs.toml` | `16592df8b25c` / 9 | `07cc8d02a4f1` / 3 | — | `9f2fe83e2b9a` / 9 | residual content differences among holders |
| `.config/gitleaks.toml` | `fc5fc9a68362` / 11 | — | — | `d7d501053ce3` / 11 | residual content differences among holders |
| `.config/hadolint.yaml` | `6f68f14e4726` / 8 | — | — | — | single holder; no cross-repo comparison |
| `.config/hidden-files/allow.toml` | `b48d5d60ce64` / 18 | — | `02522ea35187` / 3 | `15bd8f255164` / 12 | residual content differences among holders |
| `.config/mise/locks/npm-biomejs-biome/2.6.11/aube-lock.yaml` | — | — | `7fc7948faadc` / 129 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-biomejs-biome/2.6.11/package.json` | — | — | `1ade6ad73906` / 7 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-dclint/3.1.0/aube-lock.yaml` | `df7c18cf3278` / 300 | — | — | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-dclint/3.1.0/package.json` | `5e891cd01ba7` / 7 | — | — | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-dependency-cruiser/18.9.1/aube-lock.yaml` | — | — | `a776525e55b7` / 341 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-dependency-cruiser/18.9.1/package.json` | — | — | `74e7fc577a29` / 7 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-knip/6.55.0/aube-lock.yaml` | — | — | `9f5d8064fad8` / 611 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-knip/6.55.0/package.json` | — | — | `5d3fbb6d5ab6` / 7 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-typescript/7.0.2/aube-lock.yaml` | — | — | `3d06b3b23564` / 225 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-typescript/7.0.2/package.json` | — | — | `ffa91ce5cd11` / 7 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-vite/8.4.2/aube-lock.yaml` | — | — | `1d6e45ee41cb` / 461 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-vite/8.4.2/package.json` | — | — | `936c6fd9bef6` / 7 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-vitest/5.1.2/aube-lock.yaml` | — | — | `b4dcfb095004` / 650 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/npm-vitest/5.1.2/package.json` | — | — | `9d52d97fd9a4` / 7 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/pipx-import-linter/2.15/pyproject.toml` | — | — | `7480d8f5dbb9` / 5 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/pipx-import-linter/2.15/uv.lock` | — | — | `e9f84367c8eb` / 431 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/pipx-pyrefly/1.4.0/pyproject.toml` | — | — | `66e052bbfd4b` / 5 | — | single holder; no cross-repo comparison |
| `.config/mise/locks/pipx-pyrefly/1.4.0/uv.lock` | — | — | `ef9e2899856c` / 36 | — | single holder; no cross-repo comparison |
| `.config/stdlib-shadow/allow.toml` | — | — | — | `95daf38ce85b` / 4 | single holder; no cross-repo comparison |
| `.config/tag-check/allow.toml` | — | — | — | `b145c7cb56de` / 7 | single holder; no cross-repo comparison |
| `.config/typos.toml` | — | `7d9c18b46b23` / 8 | — | — | single holder; no cross-repo comparison |
| `.config/yamlfmt.yaml` | `dedf9d206bb5` / 5 | — | — | — | single holder; no cross-repo comparison |
| `.cursor/hooks.json` | — | `1c3fbd0df536` / 20 | — | — | single holder; no cross-repo comparison |
| `.editorconfig` | — | `c7da31a554ee` / 6 | `68c7e3fca3d7` / 6 | — | residual content differences among holders |
| `AGENTS.md [blueprint block]` | `8526d2f45955` / 25 | `38d1e77eeffe` / 25 | — | `5d307fd210f2` / 23 | residual content differences among holders |
| `backend/mod.just` | `206f3b99961c` / 2 | — | — | — | single holder; no cross-repo comparison |
| `biome.json` | — | `3c1bf8e2958c` / 5 | — | — | single holder; no cross-repo comparison |
| `console/biome.json` | — | — | `743e5dc859ae` / 38 | — | single holder; no cross-repo comparison |
| `console/mod.just` | — | — | `fab1497e1cc4` / 18 | — | single holder; no cross-repo comparison |
| `docs/adr/INDEX.md` | `4b4b7440e7e0` / 130 | — | — | `4edbc4dd0548` / 72 | residual content differences among holders |
| `docs/agents/architecture.md` | `6456cc667631` / 35 | `a7279041a226` / 35 | — | `37cf35d69531` / 35 | residual content differences among holders |
| `docs/agents/compose.md` | `d64b090fbf8e` / 31 | — | — | — | single holder; no cross-repo comparison |
| `docs/agents/constitution.md` | `4e0824bcb35e` / 50 | `4e0824bcb35e` / 50 | — | `4e0824bcb35e` / 50 | byte-identical among holders |
| `docs/agents/domain.md` | `12465271ce1e` / 38 | `12465271ce1e` / 38 | — | `12465271ce1e` / 38 | byte-identical among holders |
| `docs/agents/editing.md` | `f72ff17a0180` / 13 | `f72ff17a0180` / 13 | — | `f72ff17a0180` / 13 | byte-identical among holders |
| `docs/agents/gate.md` | `b4359ceb6e84` / 183 | `b4359ceb6e84` / 183 | — | `b4359ceb6e84` / 183 | byte-identical among holders |
| `docs/agents/health.md` | `462e055c4fcc` / 17 | `e2377bfb6c0c` / 17 | — | `d1023a044325` / 17 | residual content differences among holders |
| `docs/agents/issue-tracker.md` | `fc498c4ec6cb` / 61 | `fc498c4ec6cb` / 61 | — | `fc498c4ec6cb` / 61 | byte-identical among holders |
| `docs/agents/mcp.md` | `3f0917c3bed7` / 72 | `774f88db5553` / 72 | — | — | residual content differences among holders |
| `docs/agents/python.md` | `d5b793782802` / 78 | `6da195db837f` / 78 | — | `6208ebda4557` / 78 | residual content differences among holders |
| `docs/agents/shell.md` | — | `418326be347d` / 35 | — | — | single holder; no cross-repo comparison |
| `docs/agents/testing.md` | `80a48b986454` / 65 | `9f801aee5568` / 65 | — | `da22fc30404a` / 65 | residual content differences among holders |
| `docs/agents/working-with-agents.md` | `5603ae9b7c7b` / 75 | `5603ae9b7c7b` / 75 | — | `5603ae9b7c7b` / 75 | byte-identical among holders |
| `docs/agents/writing-for-agents.md` | `824aa047e11b` / 30 | `824aa047e11b` / 30 | — | `824aa047e11b` / 30 | byte-identical among holders |
| `frontend/biome.json` | `7164876f1696` / 47 | — | — | — | single holder; no cross-repo comparison |
| `frontend/mod.just` | `f6143c3b361a` / 1 | — | — | — | single holder; no cross-repo comparison |
| `pyproject.toml [init-seedable preset tables]` | `e02c5eecefd5` / 127 | `f9eb0db91127` / 96 | — | `50517a701cba` / 129 | residual content differences among holders |
| `ui/biome.json` | — | `96217f5efb39` / 18 | — | — | single holder; no cross-repo comparison |
| `ui/mod.just` | — | `e975cff34404` / 1 | — | — | single holder; no cross-repo comparison |


## Diff evidence

For each filename with different holder hashes, compare the first holder in a2kay → ogy → delegate → shelf order against every distinct other variant. Stats are whole-selected-content additions/deletions from Python difflib unified diff (three context lines); the first differing hunk is shown verbatim. Missing files have presence evidence in the tables and are not treated as empty files. This includes overlaps within the present-only class. Full differences caused by substitution would also appear here. Single-holder files have nothing to diff.

### `.claude/settings.json` — a2kay → ogy

Diff stat: 1 selected file/region changed, 12 insertions(+), 17 deletions(-).

```diff
--- a2kay/.claude/settings.json
+++ ogy/.claude/settings.json
@@ -1,17 +1,14 @@
 {
-  "env": {
-    "BD_DISABLE_METRICS": "1"
-  },
   "hooks": {
     "SessionStart": [
       {
-        "matcher": "",
         "hooks": [
           {
-            "type": "command",
-            "command": "bd prime --hook-json"
+            "command": "bd prime --hook-json",
+            "type": "command"
           }
-        ]
+        ],
+        "matcher": ""
       }
     ],
     "Stop": [
```

### `.claude/settings.json` — a2kay → delegate

Diff stat: 1 selected file/region changed, 7 insertions(+), 18 deletions(-).

```diff
--- a2kay/.claude/settings.json
+++ delegate/.claude/settings.json
@@ -1,17 +1,14 @@
 {
-  "env": {
-    "BD_DISABLE_METRICS": "1"
-  },
   "hooks": {
     "SessionStart": [
       {
-        "matcher": "",
         "hooks": [
           {
-            "type": "command",
-            "command": "bd prime --hook-json"
+            "command": "bd prime --hook-json",
+            "type": "command"
           }
-        ]
+        ],
+        "matcher": ""
       }
     ],
     "Stop": [
```

### `.config/blueprint/base.just` — a2kay → ogy

Diff stat: 1 selected file/region changed, 10 insertions(+), 24 deletions(-).

```diff
--- a2kay/.config/blueprint/base.just
+++ ogy/.config/blueprint/base.just
@@ -12,12 +12,8 @@
 # The gate: every step at once (`steps`), one timing line, a warning for a step over its budget. A green run records the tree it
 # checked (gate-runner), so the pre-push hook does not run it again on that tree.
 [group('gate')]
-check: gate-start beads-lint (steps "blueprint" "secrets" "lint-changed" "typecheck" "deps" "test" "stdlib-shadow" "dep-audit" "arch" "scripts" "frontend::lint" "frontend::types" "frontend::deps" "frontend::arch" "frontend::test" "frontend::dep-audit" "frontend::build-check" "images" "workflows" "size" "generated-contract" "generated-ui-api-types" "ui-browser") check-extra
-    uv run --project backend python -m gate_runner passed --gate check
-
-# Opt-in release gate (`[tool.blueprint.gate] release-gate = true`): every step over everything before a tag.
-[group('gate')]
-check-all: beads-lint (steps-all "blueprint" "secrets-all" "lint" "typecheck" "deps-all" "test-all" "stdlib-shadow" "dep-audit" "arch" "scripts-all" "frontend::lint" "frontend::types" "frontend::deps" "frontend::arch" "frontend::test-all" "frontend::dep-audit" "frontend::build-check" "images" "workflows" "size-all" "generated-contract" "generated-ui-api-types" "ui-browser") check-extra
+check: gate-start beads-lint (steps "blueprint" "secrets" "lint-changed" "typecheck" "deps" "test" "stdlib-shadow" "dep-audit" "arch" "scripts" "ui::lint" "ui::spell" "ui::types" "ui::deps" "ui::arch" "ui::test" "ui::dep-audit" "ui::build-check" "size") check-extra
+    uv run python -m gate_runner passed --gate check
 
 # Extension point: a repo defines `check-extra` in its own justfile to run one more thing in the gate (after the steps, before the record).
 [private]
```

### `.config/blueprint/base.just` — a2kay → shelf

Diff stat: 1 selected file/region changed, 12 insertions(+), 13 deletions(-).

```diff
--- a2kay/.config/blueprint/base.just
+++ shelf/.config/blueprint/base.just
@@ -12,12 +12,12 @@
 # The gate: every step at once (`steps`), one timing line, a warning for a step over its budget. A green run records the tree it
 # checked (gate-runner), so the pre-push hook does not run it again on that tree.
 [group('gate')]
-check: gate-start beads-lint (steps "blueprint" "secrets" "lint-changed" "typecheck" "deps" "test" "stdlib-shadow" "dep-audit" "arch" "scripts" "frontend::lint" "frontend::types" "frontend::deps" "frontend::arch" "frontend::test" "frontend::dep-audit" "frontend::build-check" "images" "workflows" "size" "generated-contract" "generated-ui-api-types" "ui-browser") check-extra
-    uv run --project backend python -m gate_runner passed --gate check
+check: gate-start beads-lint (steps "blueprint" "secrets" "lint-changed" "typecheck" "deps" "test" "stdlib-shadow" "dep-audit" "arch" "size" "scripts" "tag-check") check-extra
+    uv run python -m gate_runner passed --gate check
 
 # Opt-in release gate (`[tool.blueprint.gate] release-gate = true`): every step over everything before a tag.
 [group('gate')]
-check-all: beads-lint (steps-all "blueprint" "secrets-all" "lint" "typecheck" "deps-all" "test-all" "stdlib-shadow" "dep-audit" "arch" "scripts-all" "frontend::lint" "frontend::types" "frontend::deps" "frontend::arch" "frontend::test-all" "frontend::dep-audit" "frontend::build-check" "images" "workflows" "size-all" "generated-contract" "generated-ui-api-types" "ui-browser") check-extra
+check-all: beads-lint (steps-all "blueprint" "secrets-all" "lint" "typecheck" "deps-all" "test-all" "stdlib-shadow" "dep-audit" "arch" "size-all" "scripts-all" "tag-check") check-extra
 
 # Extension point: a repo defines `check-extra` in its own justfile to run one more thing in the gate (after the steps, before the record).
 [private]
```

### `.config/blueprint/guards.just` — a2kay → ogy

Diff stat: 1 selected file/region changed, 1 insertions(+), 6 deletions(-).

```diff
--- a2kay/.config/blueprint/guards.just
+++ ogy/.config/blueprint/guards.just
@@ -4,9 +4,4 @@
 # `size` reads the files changed against the upstream (every tracked one when that cannot be told); an old oversized file is no baseline.
 [group('gate')]
 size:
-    uv run --project backend python -I -m blueprint.size --repo {{ justfile_directory() }}
-
-# `size` over every tracked Python file (the release gate's form).
-[group('gate')]
-size-all:
-    uv run --project backend python -I -m blueprint.size --repo {{ justfile_directory() }} --all
+    uv run python -I -m blueprint.size --repo {{ justfile_directory() }}
```

### `.config/blueprint/guards.just` — a2kay → shelf

Diff stat: 1 selected file/region changed, 2 insertions(+), 2 deletions(-).

```diff
--- a2kay/.config/blueprint/guards.just
+++ shelf/.config/blueprint/guards.just
@@ -4,9 +4,9 @@
 # `size` reads the files changed against the upstream (every tracked one when that cannot be told); an old oversized file is no baseline.
 [group('gate')]
 size:
-    uv run --project backend python -I -m blueprint.size --repo {{ justfile_directory() }}
+    uv run python -I -m blueprint.size --repo {{ justfile_directory() }}
 
 # `size` over every tracked Python file (the release gate's form).
 [group('gate')]
 size-all:
-    uv run --project backend python -I -m blueprint.size --repo {{ justfile_directory() }} --all
+    uv run python -I -m blueprint.size --repo {{ justfile_directory() }} --all
```

### `.config/blueprint/node.just` — a2kay → ogy

Diff stat: 1 selected file/region changed, 3 insertions(+), 3 deletions(-).

```diff
--- a2kay/.config/blueprint/node.just
+++ ogy/.config/blueprint/node.just
@@ -1,3 +1,3 @@
-# Rendered by `blueprint gate render` -- never edit. Declares the node folder's just module; its recipes are `frontend::<recipe>`.
-# The path is explicit: a bare `mod frontend` in an imported file resolves next to that file.
-mod frontend '../../frontend/mod.just'
+# Rendered by `blueprint gate render` -- never edit. Declares the node folder's just module; its recipes are `ui::<recipe>`.
+# The path is explicit: a bare `mod ui` in an imported file resolves next to that file.
+mod ui '../../ui/mod.just'
```

### `.config/blueprint/python.just` — a2kay → ogy

Diff stat: 1 selected file/region changed, 0 insertions(+), 26 deletions(-).

```diff
--- a2kay/.config/blueprint/python.just
+++ ogy/.config/blueprint/python.just
@@ -6,35 +6,29 @@
 
 # Paths and extra steps are data in pyproject.toml `[tool.blueprint.gate]` (blueprint gate --help): a repo defines no recipe of its own.
 [group('gate')]
-[working-directory('backend')]
 lint:
     uv run blueprint gate lint
 
 # `lint` (ruff, then codespell) over the files changed against the base (gate-runner changed), for `check`; `lint` itself is the whole repo.
 [group('gate')]
-[working-directory('backend')]
 lint-changed:
     uv run blueprint gate lint --changed
 
-[working-directory('backend')]
 format:
     uv run blueprint gate format
 
 # A type warning fails the build (pyrefly's config). No slow rot.
 [group('gate')]
-[working-directory('backend')]
 typecheck:
     uv run pyrefly check
 
 # Typos in code, docstrings and docs (`lint` runs this too; here it is alone).
 [group('gate')]
-[working-directory('backend')]
 spell:
     uv run blueprint gate spell
 
 # `spell` alone over the files changed against the base (`lint-changed` runs it too).
 [group('gate')]
-[working-directory('backend')]
 spell-changed:
     uv run blueprint gate spell --changed
 
```

### `.config/blueprint/python.just` — a2kay → shelf

Diff stat: 1 selected file/region changed, 0 insertions(+), 14 deletions(-).

```diff
--- a2kay/.config/blueprint/python.just
+++ shelf/.config/blueprint/python.just
@@ -6,35 +6,29 @@
 
 # Paths and extra steps are data in pyproject.toml `[tool.blueprint.gate]` (blueprint gate --help): a repo defines no recipe of its own.
 [group('gate')]
-[working-directory('backend')]
 lint:
     uv run blueprint gate lint
 
 # `lint` (ruff, then codespell) over the files changed against the base (gate-runner changed), for `check`; `lint` itself is the whole repo.
 [group('gate')]
-[working-directory('backend')]
 lint-changed:
     uv run blueprint gate lint --changed
 
-[working-directory('backend')]
 format:
     uv run blueprint gate format
 
 # A type warning fails the build (pyrefly's config). No slow rot.
 [group('gate')]
-[working-directory('backend')]
 typecheck:
     uv run pyrefly check
 
 # Typos in code, docstrings and docs (`lint` runs this too; here it is alone).
 [group('gate')]
-[working-directory('backend')]
 spell:
     uv run blueprint gate spell
 
 # `spell` alone over the files changed against the base (`lint-changed` runs it too).
 [group('gate')]
-[working-directory('backend')]
 spell-changed:
     uv run blueprint gate spell --changed
 
```

### `.config/blueprint/shell.just` — a2kay → ogy

Diff stat: 1 selected file/region changed, 1 insertions(+), 5 deletions(-).

```diff
--- a2kay/.config/blueprint/shell.just
+++ ogy/.config/blueprint/shell.just
@@ -7,10 +7,6 @@
 scripts scope="changed":
     command -v shellcheck >/dev/null || { echo "scripts: shellcheck is not installed -- run just tools" >&2; exit 2; }
     list=$(mktemp); trap 'rm -f "$list"' EXIT
-    uv run --project backend python -m gate_runner changed --scope '{{ scope }}' --config .shellcheckrc '*.sh' > "$list"
+    uv run python -m gate_runner changed --scope '{{ scope }}' --config .shellcheckrc '*.sh' > "$list"
     [ -s "$list" ] || { echo "skipped scripts: no shell script changed"; exit 0; }
     xargs -0 shellcheck < "$list"
-
-# The release gate's form of `scripts`: every tracked shell script, not only the changed ones.
-[group('gate')]
-scripts-all: (scripts "all")
```

### `.config/blueprint/step-inputs.toml` — a2kay → ogy

Diff stat: 1 selected file/region changed, 16 insertions(+), 17 deletions(-).

```diff
--- a2kay/.config/blueprint/step-inputs.toml
+++ ogy/.config/blueprint/step-inputs.toml
@@ -3,27 +3,26 @@
 # The repo's .config/gate-inputs.toml holds only its exceptions: a list there widens a step, `[narrow]` with a reason narrows it.
 blueprint = ["*"]
 secrets = ["*"]
-lint-changed = ["backend/*"]
-typecheck = ["backend/*.py", "backend/*.pyi", "backend/*pyproject.toml", "backend/*uv.lock", "backend/*pyrefly.toml", "backend/.python-version"]
-deps = ["backend/*.py", "backend/*.pyi", "backend/*pyproject.toml", "backend/*uv.lock", "backend/.python-version"]
-test = ["backend/*"]
+lint-changed = ["*"]
+typecheck = ["*.py", "*.pyi", "*pyproject.toml", "*uv.lock", "*pyrefly.toml", ".python-version"]
+deps = ["*.py", "*.pyi", "*pyproject.toml", "*uv.lock", ".python-version"]
+test = ["*"]
 stdlib-shadow = ["*.py", "*.config/stdlib-shadow/*"]
-dep-audit = ["backend/*uv.lock", "backend/*pyproject.toml", "backend/*.config/dep-audit/*"]
-arch = ["backend/*.py", "backend/*.pyi", "backend/*pyproject.toml", "backend/*uv.lock", "backend/*.importlinter"]
+dep-audit = ["*uv.lock", "*pyproject.toml", "*.config/dep-audit/*"]
+arch = ["*.py", "*.pyi", "*pyproject.toml", "*uv.lock", "*.importlinter"]
 scripts = ["*.sh", "*.shellcheckrc"]
-"frontend::lint" = ["frontend/*", "mise.*", "*config/mise.*"]
-"frontend::types" = ["frontend/*", "mise.*", "*config/mise.*"]
-"frontend::deps" = ["frontend/*", "mise.*", "*config/mise.*"]
-"frontend::arch" = ["frontend/*", "mise.*", "*config/mise.*"]
-"frontend::test" = ["frontend/*", "mise.*", "*config/mise.*"]
-"frontend::dep-audit" = ["frontend/pnpm-lock.yaml", "frontend/package.json", "frontend/pnpm-workspace.yaml", "frontend/.npmrc", "*.config/dep-audit/*", "mise.*", "*config/mise.*"]
-"frontend::build-check" = ["frontend/*", "frontend/dist/*", "mise.*", "*config/mise.*"]
-images = ["*Dockerfile*", "*Containerfile*", "*compose*", ".dockerignore", "*.hadolint.yaml", "*.dclintrc*", "*dclint.config.js", "*.yamlfmt*", "*config/hadolint.yaml", "*config/yamlfmt.yaml", "*config/dclintrc*", "mise.*", "*config/mise.*"]
-workflows = [".github/workflows/*", "mise.*", "*config/mise.*"]
+"ui::lint" = ["ui/*", "mise.*", "*config/mise.*"]
+"ui::spell" = ["ui/*", "*typos.toml", "mise.*", "*config/mise.*"]
+"ui::types" = ["ui/*", "mise.*", "*config/mise.*"]
+"ui::deps" = ["ui/*", "mise.*", "*config/mise.*"]
+"ui::arch" = ["ui/*", "mise.*", "*config/mise.*"]
+"ui::test" = ["ui/*", "mise.*", "*config/mise.*"]
+"ui::dep-audit" = ["ui/pnpm-lock.yaml", "ui/package.json", "ui/pnpm-workspace.yaml", "ui/.npmrc", "*.config/dep-audit/*", "mise.*", "*config/mise.*"]
+"ui::build-check" = ["ui/*", "src/ogy/web/static/*", "mise.*", "*config/mise.*"]
 size = ["*.py", "*pyproject.toml"]
-generated-contract = ["contract/*", "backend/src/*", "backend/tools/*", "backend/pyproject.toml", "backend/uv.lock", "*pyproject.toml"]
-generated-ui-api-types = ["frontend/src/gen/*", "frontend/orval.config.ts", "frontend/src/shared/api/mutator.ts", "frontend/package.json", "frontend/pnpm-lock.yaml", "contract/*", "mise.toml", "mise.lock", "*pyproject.toml"]
 
 [wide]
 blueprint = "reads-everything: guard, preset, the render check and the audit read repo-wide facts"
 secrets = "change-set: scans the commits since the base"
+lint-changed = "change-set: codespell checks the changed files, whatever they are"
+test = "self-keyed: each unit and the reach selection key their own inputs"
```

### `.config/blueprint/step-inputs.toml` — a2kay → shelf

Diff stat: 1 selected file/region changed, 9 insertions(+), 18 deletions(-).

```diff
--- a2kay/.config/blueprint/step-inputs.toml
+++ shelf/.config/blueprint/step-inputs.toml
@@ -3,27 +3,18 @@
 # The repo's .config/gate-inputs.toml holds only its exceptions: a list there widens a step, `[narrow]` with a reason narrows it.
 blueprint = ["*"]
 secrets = ["*"]
-lint-changed = ["backend/*"]
-typecheck = ["backend/*.py", "backend/*.pyi", "backend/*pyproject.toml", "backend/*uv.lock", "backend/*pyrefly.toml", "backend/.python-version"]
-deps = ["backend/*.py", "backend/*.pyi", "backend/*pyproject.toml", "backend/*uv.lock", "backend/.python-version"]
-test = ["backend/*"]
+lint-changed = ["*"]
+typecheck = ["*.py", "*.pyi", "*pyproject.toml", "*uv.lock", "*pyrefly.toml", ".python-version"]
+deps = ["*.py", "*.pyi", "*pyproject.toml", "*uv.lock", ".python-version"]
+test = ["*"]
 stdlib-shadow = ["*.py", "*.config/stdlib-shadow/*"]
-dep-audit = ["backend/*uv.lock", "backend/*pyproject.toml", "backend/*.config/dep-audit/*"]
-arch = ["backend/*.py", "backend/*.pyi", "backend/*pyproject.toml", "backend/*uv.lock", "backend/*.importlinter"]
+dep-audit = ["*uv.lock", "*pyproject.toml", "*.config/dep-audit/*"]
+arch = ["*.py", "*.pyi", "*pyproject.toml", "*uv.lock", "*.importlinter"]
+size = ["*.py", "*pyproject.toml"]
 scripts = ["*.sh", "*.shellcheckrc"]
-"frontend::lint" = ["frontend/*", "mise.*", "*config/mise.*"]
-"frontend::types" = ["frontend/*", "mise.*", "*config/mise.*"]
-"frontend::deps" = ["frontend/*", "mise.*", "*config/mise.*"]
-"frontend::arch" = ["frontend/*", "mise.*", "*config/mise.*"]
-"frontend::test" = ["frontend/*", "mise.*", "*config/mise.*"]
-"frontend::dep-audit" = ["frontend/pnpm-lock.yaml", "frontend/package.json", "frontend/pnpm-workspace.yaml", "frontend/.npmrc", "*.config/dep-audit/*", "mise.*", "*config/mise.*"]
-"frontend::build-check" = ["frontend/*", "frontend/dist/*", "mise.*", "*config/mise.*"]
-images = ["*Dockerfile*", "*Containerfile*", "*compose*", ".dockerignore", "*.hadolint.yaml", "*.dclintrc*", "*dclint.config.js", "*.yamlfmt*", "*config/hadolint.yaml", "*config/yamlfmt.yaml", "*config/dclintrc*", "mise.*", "*config/mise.*"]
-workflows = [".github/workflows/*", "mise.*", "*config/mise.*"]
-size = ["*.py", "*pyproject.toml"]
-generated-contract = ["contract/*", "backend/src/*", "backend/tools/*", "backend/pyproject.toml", "backend/uv.lock", "*pyproject.toml"]
-generated-ui-api-types = ["frontend/src/gen/*", "frontend/orval.config.ts", "frontend/src/shared/api/mutator.ts", "frontend/package.json", "frontend/pnpm-lock.yaml", "contract/*", "mise.toml", "mise.lock", "*pyproject.toml"]
 
 [wide]
 blueprint = "reads-everything: guard, preset, the render check and the audit read repo-wide facts"
 secrets = "change-set: scans the commits since the base"
+lint-changed = "change-set: codespell checks the changed files, whatever they are"
+test = "self-keyed: each unit and the reach selection key their own inputs"
```

### `.config/gate-inputs.toml` — a2kay → ogy

Diff stat: 1 selected file/region changed, 3 insertions(+), 9 deletions(-).

```diff
--- a2kay/.config/gate-inputs.toml
+++ ogy/.config/gate-inputs.toml
@@ -1,9 +1,3 @@
-# a2kay's exceptions to the step inputs blueprint ships (.blueprint/step-inputs.toml, rendered; never edit). A list here widens a
-# default or declares a step of a2kay's own; `[narrow] <step> = "<why>"` would replace a default.
-# ui-test: the UI's tests read the committed wire contract (ADR 0093: tests/tools/contract/test_contract.py writes it, frontend/tests read it).
-ui-test = ["contract/*"]
-# test: backend/tests/tools/contract/test_contract.py compares the code's output with the committed contract/ (a2kay-cydc).
-test = ["contract/*"]
-# ui-browser: the real-browser layout probes (`just ui-browser`, a2kay-lsdg.29). The release gate runs every step whatever changed (`steps-all`),
-# and `check` runs a step only when one of its inputs changed: a glob that matches no file keeps it out of `check` until T9 (a2kay-lsdg.36) promotes the lane.
-ui-browser = ["frontend/.ui-browser-not-in-check"]
+# ui/tsconfig.json includes docs/design/board/qa/*.ts, and ui/biome.json extends the root biome.json.
+"ui::types" = ["docs/design/board/qa/*", "tsconfig.json"]
+"ui::lint" = ["docs/design/board/qa/*", "biome.json"]
```

### `.config/gate-inputs.toml` — a2kay → shelf

Diff stat: 1 selected file/region changed, 9 insertions(+), 9 deletions(-).

```diff
--- a2kay/.config/gate-inputs.toml
+++ shelf/.config/gate-inputs.toml
@@ -1,9 +1,9 @@
-# a2kay's exceptions to the step inputs blueprint ships (.blueprint/step-inputs.toml, rendered; never edit). A list here widens a
-# default or declares a step of a2kay's own; `[narrow] <step> = "<why>"` would replace a default.
-# ui-test: the UI's tests read the committed wire contract (ADR 0093: tests/tools/contract/test_contract.py writes it, frontend/tests read it).
-ui-test = ["contract/*"]
-# test: backend/tests/tools/contract/test_contract.py compares the code's output with the committed contract/ (a2kay-cydc).
-test = ["contract/*"]
-# ui-browser: the real-browser layout probes (`just ui-browser`, a2kay-lsdg.29). The release gate runs every step whatever changed (`steps-all`),
-# and `check` runs a step only when one of its inputs changed: a glob that matches no file keeps it out of `check` until T9 (a2kay-lsdg.36) promotes the lane.
-ui-browser = ["frontend/.ui-browser-not-in-check"]
+# This repo's exceptions to the blueprint's default step inputs (.config/blueprint/step-inputs.toml, rendered; gate-runner, ADR 0031).
+# A list here WIDENS a step's default, or declares a step of the repo's own (no default: it runs on any change until it declares).
+# fnmatch on the whole path, `*` crosses `/`. `[narrow] step = "why"` would replace a default with the list; this repo narrows nothing.
+# Change to this file, the justfile or .config/blueprint/ runs everything; so does `just check-all`.
+tag-check = ["*"]
+
+# Why a step of the repo's own runs on any change (blueprint's gate.wide-inputs-have-a-reason): `<kind>: <why>`.
+[wide]
+tag-check = "outside-files: compares versions with the tags on origin"
```

### `.config/gitleaks.toml` — a2kay → shelf

Diff stat: 1 selected file/region changed, 5 insertions(+), 5 deletions(-).

```diff
--- a2kay/.config/gitleaks.toml
+++ shelf/.config/gitleaks.toml
@@ -1,11 +1,11 @@
-# gitleaks config: the default rules, plus each false positive a2kay has seen, with why it is one.
+# gitleaks reads this file by default. The shelf holds no real secret; these are the known false positives.
 [extend]
 useDefault = true
 
 [[allowlists]]
-description = "Git trailer names a2kay writes on its commits (`key == \"A2kay-Principal\"` in services/history/commits.py): a header name, not a key"
-regexes = ['''A2kay-[A-Z][A-Za-z]+''']
+description = "the fake AWS-shaped keys blueprint's secret_scan tests plant on purpose"
+paths = ['''packages/blueprint/tests/test_secret_scan\.py''']
 
 [[allowlists]]
-description = "The fake deploy key in the clone tests (tests/services/test_vault_clone.py): its body is base64 of 'fake-key-for-tests', a key no ssh can use"
-regexes = ['''ZmFrZS1rZXktZm9yLXRlc3Rz''']
+description = "a model id in a cost test reads as a generic API key (anyllm is the package's name before the rename; history keeps it)"
+paths = ['''packages/any-?llm/tests/test_cost\.py''']
```

### `.config/hidden-files/allow.toml` — a2kay → delegate

Diff stat: 1 selected file/region changed, 2 insertions(+), 17 deletions(-).

```diff
--- a2kay/.config/hidden-files/allow.toml
+++ delegate/.config/hidden-files/allow.toml
@@ -1,18 +1,3 @@
-# Ignores, excludes and skip-headers that hide files from the lint and type gates, each with its reason (the format: blueprint/hidden_files.py).
-# Replaces .config/blind-spots/allow.toml: blueprint 0.40 dropped the blind-spots step. The three old entries (vault job copies, two
-# tools) hid files from that step's probe only and no longer hide anything.
 [allow]
-# pyrefly `project-excludes`
-"backend/**/__pycache__" = { reason = "compiled bytecode, no source" }
-"backend/**/.[!/.]*" = { reason = "hidden folders under backend/ (.venv, caches); none holds a2kay source" }
-
-# biome `files.includes` negations: generated files
-"frontend/src/gen/*" = { reason = "types and valibot schemas generated from contract/openapi.json by Orval (frontend/orval.config.ts); regenerated, never hand-edited (generated-ui-api-types)" }
-"frontend/dist/*" = { reason = "the committed Vite build, generated by `frontend::build` and diffed by `frontend::build-check`; not authored" }
-
-# biome `files.includes` does not reach: not source code (config, manifests)
-"frontend/biome.json" = { reason = "tool config, no code" }
-"frontend/knip.json" = { reason = "tool config, no code" }
-"frontend/package.json" = { reason = "package manifest, no code" }
-"frontend/components.json" = { reason = "shadcn config, no code" }
-"frontend/tsconfig.json" = { reason = "tool config, no code" }
+"**/__pycache__/**" = "Python writes compiled bytecode caches here; source modules are checked under src, tests and dev."
+"console/dist/*" = "Vite generates this shipped bundle from console/src; console::check checks the source and compares a fresh temporary build with dist."
```

### `.config/hidden-files/allow.toml` — a2kay → shelf

Diff stat: 1 selected file/region changed, 11 insertions(+), 17 deletions(-).

```diff
--- a2kay/.config/hidden-files/allow.toml
+++ shelf/.config/hidden-files/allow.toml
@@ -1,18 +1,12 @@
-# Ignores, excludes and skip-headers that hide files from the lint and type gates, each with its reason (the format: blueprint/hidden_files.py).
-# Replaces .config/blind-spots/allow.toml: blueprint 0.40 dropped the blind-spots step. The three old entries (vault job copies, two
-# tools) hid files from that step's probe only and no longer hide anything.
+# Every ignore, exclude and skip-header that hides a file from the lint or type gate, each with its reason (blueprint.hidden_files, audit row
+# `stack.hidden-files`). A key is the glob or path the audit lists, or an fnmatch pattern over it. An entry that no longer hides anything
+# fails the audit, so this list only shrinks. Why it exists: the type gate once skipped 312 production files unseen (beads j4qq, 66d2).
 [allow]
-# pyrefly `project-excludes`
-"backend/**/__pycache__" = { reason = "compiled bytecode, no source" }
-"backend/**/.[!/.]*" = { reason = "hidden folders under backend/ (.venv, caches); none holds a2kay source" }
-
-# biome `files.includes` negations: generated files
-"frontend/src/gen/*" = { reason = "types and valibot schemas generated from contract/openapi.json by Orval (frontend/orval.config.ts); regenerated, never hand-edited (generated-ui-api-types)" }
-"frontend/dist/*" = { reason = "the committed Vite build, generated by `frontend::build` and diffed by `frontend::build-check`; not authored" }
-
-# biome `files.includes` does not reach: not source code (config, manifests)
-"frontend/biome.json" = { reason = "tool config, no code" }
-"frontend/knip.json" = { reason = "tool config, no code" }
-"frontend/package.json" = { reason = "package manifest, no code" }
-"frontend/components.json" = { reason = "shadcn config, no code" }
-"frontend/tsconfig.json" = { reason = "tool config, no code" }
+"conftest.py" = "root test support: outside pyrefly project-includes (packages, tools); including tests/ and conftest.py reports 112 strict errors (2026-12-02), a decision for the owner"
+"tests/*" = "root architecture tests: outside pyrefly project-includes; the same 112 strict errors as conftest.py"
+"evals/*" = "eval fixtures are sample repos fed to blueprint, never the shelf's own code: ruff excludes them and pyrefly does not include them"
+"*.md" = "ruff 0.17 formats python fenced in markdown; the READMEs' snippets are hand-aligned illustrations the catalog projects (pyproject [tool.ruff.format] exclude)"
+"packages/convert-md/bench/engines/run_*.py" = "bench probes whose engines are never installed in the shared venv (pyproject [tool.pyrefly] project-excludes)"
+"packages/convert-md/bench/corpus/docx/_generate.py" = "fixture generator doing low-level oxml surgery, run isolated (pyproject [tool.pyrefly] project-excludes)"
+"**/__pycache__" = "bytecode caches, not source"
+"**/.[!/.]*" = "dot-folders (.venv, .git, caches), not source"
```

### `.config/mise.lock` — a2kay → ogy

Diff stat: 1 selected file/region changed, 226 insertions(+), 340 deletions(-).

```diff
--- a2kay/.config/mise.lock
+++ ogy/.config/mise.lock
@@ -1,79 +1,4 @@
 # @generated - this file is auto-generated by `mise lock` https://mise.en.dev/dev-tools/mise-lock.html
-
-[[tools.actionlint]]
-version = "1.7.12"
-backend = "aqua:rhysd/actionlint"
-
-[tools.actionlint."platforms.linux-arm64"]
-checksum = "sha256:325e971b6ba9bfa504672e29be93c24981eeb1c07576d730e9f7c8805afff0c6"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_arm64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924897"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.linux-arm64-musl"]
-checksum = "sha256:325e971b6ba9bfa504672e29be93c24981eeb1c07576d730e9f7c8805afff0c6"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_arm64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924897"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.linux-x64"]
-checksum = "sha256:8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924896"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.linux-x64-musl"]
-checksum = "sha256:8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924896"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.macos-arm64"]
-checksum = "sha256:aba9ced2dee8d27fecca3dc7feb1a7f9a52caefa1eb46f3271ea66b6e0e6953f"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_darwin_arm64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924893"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.macos-x64"]
-checksum = "sha256:5b44c3bc2255115c9b69e30efc0fecdf498fdb63c5d58e17084fd5f16324c644"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_darwin_amd64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924880"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.windows-x64"]
-checksum = "sha256:6e7241b51e6817ea6a047693d8e6fed13b31819c9a0dd6c5a726e1592d22f6e9"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_windows_amd64.zip"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924919"
-provenance = "github-attestations"
-
-[[tools."aqua:reteps/dockerfmt"]]
-version = "0.5.4"
-backend = "aqua:reteps/dockerfmt"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-arm64"]
-checksum = "sha256:f8b37047f35a24fe09df7c7341b826acd7f25917f5757fd72c3e8eef17b66e5d"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-arm64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759353"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-arm64-musl"]
-checksum = "sha256:f8b37047f35a24fe09df7c7341b826acd7f25917f5757fd72c3e8eef17b66e5d"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-arm64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759353"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-x64"]
-checksum = "sha256:0a0f5eafd81a76c8a5d04be8d9b5a5fc00c0054a0ea5cc0512377c13c86859bc"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-amd64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759354"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-x64-musl"]
-checksum = "sha256:0a0f5eafd81a76c8a5d04be8d9b5a5fc00c0054a0ea5cc0512377c13c86859bc"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-amd64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759354"
-
-[tools."aqua:reteps/dockerfmt"."platforms.macos-arm64"]
-checksum = "sha256:161b00d14c9b8851e601b665412ae2e9229aa2754e329ce632d60df3d0661c9e"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-darwin-arm64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759365"
 
 [[tools.ast-grep]]
 version = "0.51.3"
```

### `.config/mise.lock` — a2kay → delegate

Diff stat: 1 selected file/region changed, 262 insertions(+), 240 deletions(-).

```diff
--- a2kay/.config/mise.lock
+++ delegate/.config/mise.lock
@@ -1,161 +1,94 @@
-# @generated - this file is auto-generated by `mise lock` https://mise.en.dev/dev-tools/mise-lock.html
-
-[[tools.actionlint]]
-version = "1.7.12"
-backend = "aqua:rhysd/actionlint"
-
-[tools.actionlint."platforms.linux-arm64"]
-checksum = "sha256:325e971b6ba9bfa504672e29be93c24981eeb1c07576d730e9f7c8805afff0c6"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_arm64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924897"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.linux-arm64-musl"]
-checksum = "sha256:325e971b6ba9bfa504672e29be93c24981eeb1c07576d730e9f7c8805afff0c6"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_arm64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924897"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.linux-x64"]
-checksum = "sha256:8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924896"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.linux-x64-musl"]
-checksum = "sha256:8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924896"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.macos-arm64"]
-checksum = "sha256:aba9ced2dee8d27fecca3dc7feb1a7f9a52caefa1eb46f3271ea66b6e0e6953f"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_darwin_arm64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924893"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.macos-x64"]
-checksum = "sha256:5b44c3bc2255115c9b69e30efc0fecdf498fdb63c5d58e17084fd5f16324c644"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_darwin_amd64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924880"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.windows-x64"]
-checksum = "sha256:6e7241b51e6817ea6a047693d8e6fed13b31819c9a0dd6c5a726e1592d22f6e9"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_windows_amd64.zip"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924919"
-provenance = "github-attestations"
-
-[[tools."aqua:reteps/dockerfmt"]]
-version = "0.5.4"
-backend = "aqua:reteps/dockerfmt"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-arm64"]
-checksum = "sha256:f8b37047f35a24fe09df7c7341b826acd7f25917f5757fd72c3e8eef17b66e5d"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-arm64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759353"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-arm64-musl"]
-checksum = "sha256:f8b37047f35a24fe09df7c7341b826acd7f25917f5757fd72c3e8eef17b66e5d"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-arm64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759353"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-x64"]
-checksum = "sha256:0a0f5eafd81a76c8a5d04be8d9b5a5fc00c0054a0ea5cc0512377c13c86859bc"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-amd64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759354"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-x64-musl"]
-checksum = "sha256:0a0f5eafd81a76c8a5d04be8d9b5a5fc00c0054a0ea5cc0512377c13c86859bc"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-amd64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759354"
-
-[tools."aqua:reteps/dockerfmt"."platforms.macos-arm64"]
-checksum = "sha256:161b00d14c9b8851e601b665412ae2e9229aa2754e329ce632d60df3d0661c9e"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-darwin-arm64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759365"
+# @generated - this file is auto-generated by `mise lock` https://mise.jdx.dev/dev-tools/mise-lock.html
+
+lockfile_version = 5
 
 [[tools.ast-grep]]
 version = "0.51.3"
 backend = "aqua:ast-grep/ast-grep"
+specifiers = ["0.51.3"]
 
 [tools.ast-grep."platforms.linux-arm64"]
 checksum = "sha256:5b44fd68e78744934b359b07badce347d4197ed50b341d50f1f99d056ecedb08"
+checksum_source = "mise-versions"
 url = "https://github.com/ast-grep/ast-grep/releases/download/0.51.3/app-aarch64-unknown-linux-gnu.zip"
 url_api = "https://api.github.com/repos/ast-grep/ast-grep/releases/assets/753397190"
 
 [tools.ast-grep."platforms.linux-arm64-musl"]
 checksum = "sha256:5b44fd68e78744934b359b07badce347d4197ed50b341d50f1f99d056ecedb08"
+checksum_source = "mise-versions"
 url = "https://github.com/ast-grep/ast-grep/releases/download/0.51.3/app-aarch64-unknown-linux-gnu.zip"
 url_api = "https://api.github.com/repos/ast-grep/ast-grep/releases/assets/753397190"
 
 [tools.ast-grep."platforms.linux-x64"]
 checksum = "sha256:22803eb0c5bf83164fb7fd76d4721d355ecf0c8466ef47342c1ec7d80897ca47"
+checksum_source = "mise-versions"
 url = "https://github.com/ast-grep/ast-grep/releases/download/0.51.3/app-x86_64-unknown-linux-gnu.zip"
 url_api = "https://api.github.com/repos/ast-grep/ast-grep/releases/assets/753396224"
 
 [tools.ast-grep."platforms.linux-x64-musl"]
 checksum = "sha256:22803eb0c5bf83164fb7fd76d4721d355ecf0c8466ef47342c1ec7d80897ca47"
+checksum_source = "mise-versions"
 url = "https://github.com/ast-grep/ast-grep/releases/download/0.51.3/app-x86_64-unknown-linux-gnu.zip"
 url_api = "https://api.github.com/repos/ast-grep/ast-grep/releases/assets/753396224"
 
 [tools.ast-grep."platforms.macos-arm64"]
 checksum = "sha256:7954eab1e2803d1485f263377be7f359db6d3915312b5d773cd575eb009330b1"
+checksum_source = "mise-versions"
 url = "https://github.com/ast-grep/ast-grep/releases/download/0.51.3/app-aarch64-apple-darwin.zip"
 url_api = "https://api.github.com/repos/ast-grep/ast-grep/releases/assets/753396910"
 
 [tools.ast-grep."platforms.macos-x64"]
 checksum = "sha256:af04ed50179e51316a0139b8bb39502a3841d6c8e9fd9a4bac40987a8c7c3acd"
+checksum_source = "mise-versions"
 url = "https://github.com/ast-grep/ast-grep/releases/download/0.51.3/app-x86_64-apple-darwin.zip"
 url_api = "https://api.github.com/repos/ast-grep/ast-grep/releases/assets/753390489"
 
 [tools.ast-grep."platforms.windows-x64"]
 checksum = "sha256:1f27ff60ee033bdfe5d7ea781a869e410b2d882d6c84a6afea8280fc4bbf0716"
+checksum_source = "mise-versions"
 url = "https://github.com/ast-grep/ast-grep/releases/download/0.51.3/app-x86_64-pc-windows-msvc.zip"
 url_api = "https://api.github.com/repos/ast-grep/ast-grep/releases/assets/753401129"
 
-[[tools.docker-compose]]
-version = "5.6.0"
-backend = "github:docker/compose"
-
-[tools.docker-compose."platforms.linux-arm64"]
-checksum = "sha256:733ec76717ceb59052a9609b9dadfb523b2df8eab57a54212872d10a58078ea2"
-url = "https://github.com/docker/compose/releases/download/v5.6.0/docker-compose-linux-aarch64"
-url_api = "https://api.github.com/repos/docker/compose/releases/assets/605922781"
-
-[tools.docker-compose."platforms.linux-arm64-musl"]
-checksum = "sha256:733ec76717ceb59052a9609b9dadfb523b2df8eab57a54212872d10a58078ea2"
-url = "https://github.com/docker/compose/releases/download/v5.6.0/docker-compose-linux-aarch64"
-url_api = "https://api.github.com/repos/docker/compose/releases/assets/605922781"
-
-[tools.docker-compose."platforms.linux-x64"]
-checksum = "sha256:40343e21ca777173e69cff5dbafeb37c6f81f3b0d57d9e597f036e95eb63e76a"
-url = "https://github.com/docker/compose/releases/download/v5.6.0/docker-compose-linux-x86_64"
-url_api = "https://api.github.com/repos/docker/compose/releases/assets/605922749"
-
-[tools.docker-compose."platforms.linux-x64-musl"]
-checksum = "sha256:40343e21ca777173e69cff5dbafeb37c6f81f3b0d57d9e597f036e95eb63e76a"
-url = "https://github.com/docker/compose/releases/download/v5.6.0/docker-compose-linux-x86_64"
-url_api = "https://api.github.com/repos/docker/compose/releases/assets/605922749"
-
-[tools.docker-compose."platforms.macos-arm64"]
-checksum = "sha256:bd714a42b46e51757fc1121085b3096b9064e3f80d3ca5a991e33f44df4f43c9"
-url = "https://github.com/docker/compose/releases/download/v5.6.0/docker-compose-darwin-aarch64"
-url_api = "https://api.github.com/repos/docker/compose/releases/assets/605922795"
-
-[tools.docker-compose."platforms.macos-x64"]
-checksum = "sha256:c76e3abf5fde1aeb3bd7c7306ff15bef2246afc1f9e54832a0a050dd7cdfb2f8"
-url = "https://github.com/docker/compose/releases/download/v5.6.0/docker-compose-darwin-x86_64"
-url_api = "https://api.github.com/repos/docker/compose/releases/assets/605922764"
-
-[tools.docker-compose."platforms.windows-x64"]
-checksum = "sha256:8aeaa0055e660e12cf07cd70680dc8333957fe6718528b91ec3da084eab62483"
-url = "https://github.com/docker/compose/releases/download/v5.6.0/docker-compose-windows-x86_64.exe"
-url_api = "https://api.github.com/repos/docker/compose/releases/assets/605922745"
+[[tools.bats]]
+version = "1.14.0"
+backend = "aqua:bats-core/bats-core"
+specifiers = ["1.14.0"]
+unsupported_platforms = ["windows-x64"]
+
+[tools.bats."platforms.linux-arm64"]
+checksum = "sha256:bb537b70b15b732f6d8827dd6578e3d8ce166636ce1f18ea9a074184fcce9177"
+url = "https://github.com/bats-core/bats-core/archive/refs/tags/v1.14.0.tar.gz"
+url_api = "https://api.github.com/repos/bats-core/bats-core/tarball/refs/tags/v1.14.0"
+
+[tools.bats."platforms.linux-arm64-musl"]
+checksum = "sha256:bb537b70b15b732f6d8827dd6578e3d8ce166636ce1f18ea9a074184fcce9177"
+url = "https://github.com/bats-core/bats-core/archive/refs/tags/v1.14.0.tar.gz"
+url_api = "https://api.github.com/repos/bats-core/bats-core/tarball/refs/tags/v1.14.0"
+
+[tools.bats."platforms.linux-x64"]
+checksum = "sha256:bb537b70b15b732f6d8827dd6578e3d8ce166636ce1f18ea9a074184fcce9177"
+url = "https://github.com/bats-core/bats-core/archive/refs/tags/v1.14.0.tar.gz"
+url_api = "https://api.github.com/repos/bats-core/bats-core/tarball/refs/tags/v1.14.0"
+
+[tools.bats."platforms.linux-x64-musl"]
+checksum = "sha256:bb537b70b15b732f6d8827dd6578e3d8ce166636ce1f18ea9a074184fcce9177"
+url = "https://github.com/bats-core/bats-core/archive/refs/tags/v1.14.0.tar.gz"
+url_api = "https://api.github.com/repos/bats-core/bats-core/tarball/refs/tags/v1.14.0"
+
+[tools.bats."platforms.macos-arm64"]
+checksum = "sha256:bb537b70b15b732f6d8827dd6578e3d8ce166636ce1f18ea9a074184fcce9177"
+url = "https://github.com/bats-core/bats-core/archive/refs/tags/v1.14.0.tar.gz"
+url_api = "https://api.github.com/repos/bats-core/bats-core/tarball/refs/tags/v1.14.0"
+
+[tools.bats."platforms.macos-x64"]
+checksum = "sha256:bb537b70b15b732f6d8827dd6578e3d8ce166636ce1f18ea9a074184fcce9177"
+url = "https://github.com/bats-core/bats-core/archive/refs/tags/v1.14.0.tar.gz"
+url_api = "https://api.github.com/repos/bats-core/bats-core/tarball/refs/tags/v1.14.0"
 
 [[tools."github:gastownhall/beads"]]
 version = "1.3.1"
 backend = "github:gastownhall/beads"
+specifiers = ["1.3.1"]
 
 [tools."github:gastownhall/beads"."platforms.linux-arm64"]
 checksum = "sha256:c3b32c71a6c0cd6358a12c28272b17e6818db991da192f87df52339c222e423a"
```

### `.config/mise.lock` — a2kay → shelf

Diff stat: 1 selected file/region changed, 2885 insertions(+), 410 deletions(-).

```diff
--- a2kay/.config/mise.lock
+++ shelf/.config/mise.lock
@@ -1,83 +1,2171 @@
-# @generated - this file is auto-generated by `mise lock` https://mise.en.dev/dev-tools/mise-lock.html
-
-[[tools.actionlint]]
-version = "1.7.12"
-backend = "aqua:rhysd/actionlint"
-
-[tools.actionlint."platforms.linux-arm64"]
-checksum = "sha256:325e971b6ba9bfa504672e29be93c24981eeb1c07576d730e9f7c8805afff0c6"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_arm64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924897"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.linux-arm64-musl"]
-checksum = "sha256:325e971b6ba9bfa504672e29be93c24981eeb1c07576d730e9f7c8805afff0c6"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_arm64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924897"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.linux-x64"]
-checksum = "sha256:8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924896"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.linux-x64-musl"]
-checksum = "sha256:8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924896"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.macos-arm64"]
-checksum = "sha256:aba9ced2dee8d27fecca3dc7feb1a7f9a52caefa1eb46f3271ea66b6e0e6953f"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_darwin_arm64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924893"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.macos-x64"]
-checksum = "sha256:5b44c3bc2255115c9b69e30efc0fecdf498fdb63c5d58e17084fd5f16324c644"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_darwin_amd64.tar.gz"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924880"
-provenance = "github-attestations"
-
-[tools.actionlint."platforms.windows-x64"]
-checksum = "sha256:6e7241b51e6817ea6a047693d8e6fed13b31819c9a0dd6c5a726e1592d22f6e9"
-url = "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_windows_amd64.zip"
-url_api = "https://api.github.com/repos/rhysd/actionlint/releases/assets/384924919"
-provenance = "github-attestations"
-
-[[tools."aqua:reteps/dockerfmt"]]
-version = "0.5.4"
-backend = "aqua:reteps/dockerfmt"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-arm64"]
-checksum = "sha256:f8b37047f35a24fe09df7c7341b826acd7f25917f5757fd72c3e8eef17b66e5d"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-arm64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759353"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-arm64-musl"]
-checksum = "sha256:f8b37047f35a24fe09df7c7341b826acd7f25917f5757fd72c3e8eef17b66e5d"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-arm64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759353"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-x64"]
-checksum = "sha256:0a0f5eafd81a76c8a5d04be8d9b5a5fc00c0054a0ea5cc0512377c13c86859bc"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-amd64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759354"
-
-[tools."aqua:reteps/dockerfmt"."platforms.linux-x64-musl"]
-checksum = "sha256:0a0f5eafd81a76c8a5d04be8d9b5a5fc00c0054a0ea5cc0512377c13c86859bc"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-linux-amd64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759354"
-
-[tools."aqua:reteps/dockerfmt"."platforms.macos-arm64"]
-checksum = "sha256:161b00d14c9b8851e601b665412ae2e9229aa2754e329ce632d60df3d0661c9e"
-url = "https://github.com/reteps/dockerfmt/releases/download/v0.5.4/dockerfmt-v0.5.4-darwin-arm64.tar.gz"
-url_api = "https://api.github.com/repos/reteps/dockerfmt/releases/assets/459759365"
+# @generated - this file is auto-generated by `mise lock` https://mise.jdx.dev/dev-tools/mise-lock.html
+
+lockfile_version = 3
+
+[conda-packages.linux-arm64."_openmp_mutex-4.5-20_gnu@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/_openmp_mutex-4.5-20_gnu.conda"
+checksum = "sha256:a2527b1d81792a0ccd2c05850960df119c2b6d8f5fdec97f2db7d25dc23b1068"
+
+[conda-packages.linux-arm64."alsa-lib-1.2.16.1-h5bc82ec_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/alsa-lib-1.2.16.1-h5bc82ec_1.conda"
+checksum = "sha256:ac5d76b14009cd6591f39dd4e07ea641a91bb3759889fed34f7750e7a7e9a929"
+
+[conda-packages.linux-arm64."aom-3.9.1-hcccb83c_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/aom-3.9.1-hcccb83c_0.conda"
+checksum = "sha256:ac438ce5d3d3673a9188b535fc7cda413b479f0d52536aeeac1bd82faa656ea0"
+
+[conda-packages.linux-arm64."bzip2-1.0.8-h4777abc_10@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/bzip2-1.0.8-h4777abc_10.conda"
+checksum = "sha256:24eacc8a20fd7c4616566178562bef7f9344eb4a8700cfc3180fa75a6ff9d39f"
+
+[conda-packages.linux-arm64."ca-certificates-2026.11.20-hbd8a1cb_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/ca-certificates-2026.11.20-hbd8a1cb_0.conda"
+checksum = "sha256:8c104262bf331b14478e36c6cedd63b558d4b7ff96f218742a91878353edeed1"
+
+[conda-packages.linux-arm64."cairo-1.18.6-h3a60bb3_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/cairo-1.18.6-h3a60bb3_2.conda"
+checksum = "sha256:5e49e97586b2a20b45f5cb35e9a61032b1e8cc0a08426b69a58e016a78adc1bb"
+
+[conda-packages.linux-arm64."dav1d-1.2.1-h31becfc_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/dav1d-1.2.1-h31becfc_0.conda"
+checksum = "sha256:33fe66d025cf5bac7745196d1a3dd7a437abcf2dbce66043e9745218169f7e17"
+
+[conda-packages.linux-arm64."dbus-1.16.2-h5208175_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/dbus-1.16.2-h5208175_2.conda"
+checksum = "sha256:c5ba09c967c1fd7706f12a58f211558e73a140749abe4fc890db17d6cd7e7870"
+
+[conda-packages.linux-arm64."font-ttf-dejavu-sans-mono-2.37-hab24e00_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-dejavu-sans-mono-2.37-hab24e00_0.tar.bz2"
+checksum = "sha256:58d7f40d2940dd0a8aa28651239adbf5613254df0f75789919c4e6762054403b"
+
+[conda-packages.linux-arm64."font-ttf-inconsolata-3.000-h77eed37_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-inconsolata-3.000-h77eed37_0.tar.bz2"
+checksum = "sha256:c52a29fdac682c20d252facc50f01e7c2e7ceac52aa9817aaf0bb83f7559ec5c"
+
+[conda-packages.linux-arm64."font-ttf-source-code-pro-2.038-h77eed37_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-source-code-pro-2.038-h77eed37_0.tar.bz2"
+checksum = "sha256:00925c8c055a2275614b4d983e1df637245e19058d79fc7dd1a93b8d9fb4b139"
+
+[conda-packages.linux-arm64."font-ttf-ubuntu-0.83-h77eed37_4@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-ubuntu-0.83-h77eed37_4.conda"
+checksum = "sha256:a7384ac883b1acf492fd1aef27431f0f1a647bbb8b5709a1bfab11b0a765f5e5"
+
+[conda-packages.linux-arm64."fontconfig-2.18.4-ha4b22b4_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/fontconfig-2.18.4-ha4b22b4_0.conda"
+checksum = "sha256:8453f5225903af2468ae479c1ba421dc6de64a22f9d67a2771dfd8536ce44d1d"
+
+[conda-packages.linux-arm64."fonts-conda-ecosystem-1-0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/fonts-conda-ecosystem-1-0.tar.bz2"
+checksum = "sha256:a997f2f1921bb9c9d76e6fa2f6b408b7fa549edd349a77639c9fe7a23ea93e61"
+
+[conda-packages.linux-arm64."fonts-conda-forge-1-hc364b38_1@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/fonts-conda-forge-1-hc364b38_1.conda"
+checksum = "sha256:54eea8469786bc2291cc40bca5f46438d3e062a399e8f53f013b6a9f50e98333"
+
+[conda-packages.linux-arm64."freetype-2.15.0-h8af1aa0_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/freetype-2.15.0-h8af1aa0_0.conda"
+checksum = "sha256:19968af076d092faeb9015bd4a1311bd84f0825d3ceb6affb2ede94e63889c3a"
+
+[conda-packages.linux-arm64."fribidi-1.0.18-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/fribidi-1.0.18-h5bc82ec_0.conda"
+checksum = "sha256:775ac859c1f7bfa35a1da605c4432f46aefaa933e910f147b52eb47d59e4e0df"
+
+[conda-packages.linux-arm64."gdk-pixbuf-2.44.8-h1aafd37_4@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/gdk-pixbuf-2.44.8-h1aafd37_4.conda"
+checksum = "sha256:237f26dca406d0fe646cf5f68b315136f74351bf06c620b1f83adc97301802bf"
+
+[conda-packages.linux-arm64."glslang-16.7.0-ha162a40_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/glslang-16.7.0-ha162a40_0.conda"
+checksum = "sha256:a2ee8a914bde6235852045185f03bce4596f5b1a7a179012c92997d17a216d06"
+
+[conda-packages.linux-arm64."gmp-6.3.0-h4d6b352_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/gmp-6.3.0-h4d6b352_3.conda"
+checksum = "sha256:ab165962a7316f269a7bde936aa442bf69f0fed97a497e63ec28f366b4999037"
+
+[conda-packages.linux-arm64."graphite2-1.3.15-h7ac5ae9_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/graphite2-1.3.15-h7ac5ae9_1.conda"
+checksum = "sha256:5be01914b445dfbde85a4751b1d12b331740e7af68a86e4ef6313ab38a870fdd"
+
+[conda-packages.linux-arm64."harfbuzz-15.2.0-h8af1aa0_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/harfbuzz-15.2.0-h8af1aa0_0.conda"
+checksum = "sha256:8752bbe308d190855c311723462b1f281bb48bcfe76235d69a13a7c2882b9758"
+
+[conda-packages.linux-arm64."icu-79.1-py313h6ffeb17_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/icu-79.1-py313h6ffeb17_0.conda"
+checksum = "sha256:3a9980bb831de258c56d6861fb7bc5aeaadb7cbc143a684b56b1d178dc9a24e9"
+
+[conda-packages.linux-arm64."lame-3.100-h4e544f5_1003@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/lame-3.100-h4e544f5_1003.tar.bz2"
+checksum = "sha256:2502904a42df6d94bd743f7b73915415391dd6d31d5f50cb57c0a54a108e7b0a"
+
+[conda-packages.linux-arm64."lcms2-2.20-h137c43b_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/lcms2-2.20-h137c43b_0.conda"
+checksum = "sha256:a290aca8d241587bff48c8b5b31f2682f3b2d83f5f587aad17af07d5e5b16182"
+
+[conda-packages.linux-arm64."lerc-4.3.0-h0e9b339_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/lerc-4.3.0-h0e9b339_0.conda"
+checksum = "sha256:1a4dc695b608c9ca12d15b2566230f0b3798701810b2e1c27d7acdde42a60f7b"
+
+[conda-packages.linux-arm64."libabseil-20260107.1-cxx17_h6983b43_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libabseil-20260107.1-cxx17_h6983b43_0.conda"
+checksum = "sha256:37675140819e10235a8ff342cb09f688f843ac390b64856d8e230700bbd7d5aa"
+
+[conda-packages.linux-arm64."libass-0.17.4-hcfe818d_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libass-0.17.4-hcfe818d_0.conda"
+checksum = "sha256:cb19ad0b8f9cb469c78d26af9c49c790e5f746bb8a348ec10b681a98f05d1dc7"
+
+[conda-packages.linux-arm64."libbrotlicommon-1.2.1-h384ecca_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libbrotlicommon-1.2.1-h384ecca_1.conda"
+checksum = "sha256:f2fdfc09d04a4d2c705d931615955ef7b0e03e4c3e2a96b8cbacf9bdfd9b44b6"
+
+[conda-packages.linux-arm64."libbrotlidec-1.2.1-h011f0d3_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libbrotlidec-1.2.1-h011f0d3_1.conda"
+checksum = "sha256:204d6f6722074f8fe4f37e9e20eaa8101b3f9127faa43d3d53e4817cf96600df"
+
+[conda-packages.linux-arm64."libbrotlienc-1.2.1-hb247b97_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libbrotlienc-1.2.1-hb247b97_1.conda"
+checksum = "sha256:7961cb255ff5f77d27eae14406467c3cb0f0eaec1a6c13050879f3b125ce9774"
+
+[conda-packages.linux-arm64."libcap-2.78-hfcc8634_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libcap-2.78-hfcc8634_1.conda"
+checksum = "sha256:6487e7644d062e18d389c11a9a3183e5a71c2652d05fdd88dbd063ad09f7ad4b"
+
+[conda-packages.linux-arm64."libdeflate-1.27-h479e24b_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libdeflate-1.27-h479e24b_0.conda"
+checksum = "sha256:e603b0528f0bb8213d8e4716dad7545d2c150b37f0ca1bcc72698857457f1357"
+
+[conda-packages.linux-arm64."libdovi-3.4.0-h286a8f0_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libdovi-3.4.0-h286a8f0_1.conda"
+checksum = "sha256:c251cd0dd3bb01f73d506b77375eae7a02400ee695aac989045a5b30b2ca8317"
+
+[conda-packages.linux-arm64."libdrm-2.4.134-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libdrm-2.4.134-h5bc82ec_0.conda"
+checksum = "sha256:6803265ffd7a71fe1f7799bf5fbd0e8d9ca5e5eacf585641e1aa5598e35b2132"
+
+[conda-packages.linux-arm64."libegl-1.7.0-hd24410f_5@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libegl-1.7.0-hd24410f_5.conda"
+checksum = "sha256:8d80ccab2fd622ae38931691c27952e56a5d3007ff920efd9f3ff52e2c81a251"
+
+[conda-packages.linux-arm64."libexpat-2.11.0-h4154aff_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libexpat-2.11.0-h4154aff_0.conda"
+checksum = "sha256:7366ffd7532a5b4698267a0b7f1aee3204aa0755d2dd2b0e6109e7e2958c9c57"
+
+[conda-packages.linux-arm64."libffi-3.7.0-hdaad0be_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libffi-3.7.0-hdaad0be_1.conda"
+checksum = "sha256:b1879d78b622c5f4817fd6d77fe7ae3ab7b501542e3c2f4ac77198c54c62c189"
+
+[conda-packages.linux-arm64."libflac-1.5.0-he9c94f4_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libflac-1.5.0-he9c94f4_1.conda"
+checksum = "sha256:175cdc1865c3d6becc87e96bf44010a8e14f3021600ddad59417ed36e677b1ea"
+
+[conda-packages.linux-arm64."libfreetype-2.15.0-h8af1aa0_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libfreetype-2.15.0-h8af1aa0_0.conda"
+checksum = "sha256:9e7500cf82fe7d56b4897dda506a1c0a47bc3804759fedfa8d50c5297086c955"
+
+[conda-packages.linux-arm64."libfreetype6-2.15.0-h9cc7050_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libfreetype6-2.15.0-h9cc7050_0.conda"
+checksum = "sha256:3c90642318e021ffc241670f040a7699c23ca20a75ec4c64d60e09adcd336d35"
+
+[conda-packages.linux-arm64."libgcc-16.2.0-h205dda4_7@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libgcc-16.2.0-h205dda4_7.conda"
+checksum = "sha256:eae7a3449d5a3b5351c5427137c076cc3fc826645c7bfc42dc10772b783826f1"
+
+[conda-packages.linux-arm64."libgcc-ng-16.2.0-he9431aa_7@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libgcc-ng-16.2.0-he9431aa_7.conda"
+checksum = "sha256:d7502682cfce6f51aabd40bba63cd6b46db3d3e4b67abdb00f54ae72332523db"
+
+[conda-packages.linux-arm64."libgl-1.7.0-hd24410f_5@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libgl-1.7.0-hd24410f_5.conda"
+checksum = "sha256:f1814f83ebb510cd51147fa1578b7c77eaefcca3b1ce5e32c48b62c114e39de6"
+
+[conda-packages.linux-arm64."libglib-2.90.2-h417b6b3_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libglib-2.90.2-h417b6b3_0.conda"
+checksum = "sha256:27a7380421ce5e8b8c6dd6aca862c24bff00c6bb17cefcc0f0fc58c543bf42bf"
+
+[conda-packages.linux-arm64."libglvnd-1.7.0-hd24410f_5@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libglvnd-1.7.0-hd24410f_5.conda"
+checksum = "sha256:3d9447104ba1611cffbef1ce209a07f516db2eba0ed76d5af84fc344549b1fa1"
+
+[conda-packages.linux-arm64."libglx-1.7.0-hd24410f_5@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libglx-1.7.0-hd24410f_5.conda"
+checksum = "sha256:4440c7ae251efa83bb7bc0d3fd25ba901640cc712b1284c75d7b8333e1c4b62e"
+
+[conda-packages.linux-arm64."libgomp-16.2.0-h8acb6b2_7@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libgomp-16.2.0-h8acb6b2_7.conda"
+checksum = "sha256:4406fd67c5beeb99b9372f9bf07aa3e40ca141e337eceebac3ff64aa72799494"
+
+[conda-packages.linux-arm64."libharfbuzz-15.2.0-h6547967_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libharfbuzz-15.2.0-h6547967_0.conda"
+checksum = "sha256:bed88295d0786503ad25d1f9efe74d2e8406d8e65e1271f6785b4bafb693e40a"
+
+[conda-packages.linux-arm64."libharfbuzz-devel-15.2.0-h6547967_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libharfbuzz-devel-15.2.0-h6547967_0.conda"
+checksum = "sha256:817118d5c651207bf72396c0ef156d65728e11ef1f6ff066a05ffa5d43888952"
+
+[conda-packages.linux-arm64."libhwloc-2.15.0-default_h6575321_1001@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libhwloc-2.15.0-default_h6575321_1001.conda"
+checksum = "sha256:4a916054702b44f515f9002dad7dfc8626f7f09ab262a36782b3be63fd89407f"
+
+[conda-packages.linux-arm64."libhwy-1.4.0-h996897a_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libhwy-1.4.0-h996897a_2.conda"
+checksum = "sha256:def8477d34b7c6bc50ed4636c715f5401eda268473dee4fe2944123f8543e66e"
+
+[conda-packages.linux-arm64."libiconv-1.18-h1ea5142_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libiconv-1.18-h1ea5142_3.conda"
+checksum = "sha256:d22c666eb887afd2119aac2110e23a0e817e9391bda99293421f7c46dab1564c"
+
+[conda-packages.linux-arm64."libjpeg-turbo-3.2.1-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libjpeg-turbo-3.2.1-h5bc82ec_0.conda"
+checksum = "sha256:7282bf482155fac749a1a67e86bfa542688e316d165abc98f54ba957c32dd2ce"
+
+[conda-packages.linux-arm64."libjxl-0.11.2-hbae46ee_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libjxl-0.11.2-hbae46ee_1.conda"
+checksum = "sha256:237bbfa18c4f245a24000c12924d61a9e54f7e6f689f405c0dc8e188a40de890"
+
+[conda-packages.linux-arm64."liblzma-5.8.5-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/liblzma-5.8.5-h5bc82ec_0.conda"
+checksum = "sha256:f7514ec0062c4515e503084d4bfdc9ce0e4d53ba12b2e4321ee7e700f70d4dcb"
+
+[conda-packages.linux-arm64."libogg-1.3.5-h8c2e508_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libogg-1.3.5-h8c2e508_2.conda"
+checksum = "sha256:9d895fbb93f9ab5338594236d1b1f1c05b75a0ec628ff4ddc97493d112511027"
+
+[conda-packages.linux-arm64."libopenvino-2026.0.0-h1915271_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-2026.0.0-h1915271_1.conda"
+checksum = "sha256:6f8558cc4ee4d490db88640e71d3f79fa7552701d91c09ad6f1371dadb9bd3f1"
+
+[conda-packages.linux-arm64."libopenvino-arm-cpu-plugin-2026.0.0-h1915271_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-arm-cpu-plugin-2026.0.0-h1915271_1.conda"
+checksum = "sha256:8fff4375f324bdf8a3fe20c489710b692340007b7af2da1d14f6832990c24891"
+
+[conda-packages.linux-arm64."libopenvino-auto-batch-plugin-2026.0.0-h3d5001d_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-auto-batch-plugin-2026.0.0-h3d5001d_1.conda"
+checksum = "sha256:da7926f66318e539c9f20c2f5f3719a5ba663c6b9d5471e5223d290450219748"
+
+[conda-packages.linux-arm64."libopenvino-auto-plugin-2026.0.0-h3d5001d_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-auto-plugin-2026.0.0-h3d5001d_1.conda"
+checksum = "sha256:20f1958e160c64f3d207f1dbdb6960cc5642070a472bebffc0d587b2f6429033"
+
+[conda-packages.linux-arm64."libopenvino-hetero-plugin-2026.0.0-he07c6df_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-hetero-plugin-2026.0.0-he07c6df_1.conda"
+checksum = "sha256:3778ea3887c9a9300761e3f39ce86976746a35aa1392a4b76e4e4d3ce9e095b4"
+
+[conda-packages.linux-arm64."libopenvino-ir-frontend-2026.0.0-he07c6df_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-ir-frontend-2026.0.0-he07c6df_1.conda"
+checksum = "sha256:5d191b9d29fb2bbaca95bcd7325fbc3329c1049eccda4b84cfd79c64d4b6dc83"
+
+[conda-packages.linux-arm64."libopenvino-onnx-frontend-2026.0.0-h558496d_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-onnx-frontend-2026.0.0-h558496d_1.conda"
+checksum = "sha256:9496ef9b24c3dcf3dda58a11360095fdd427d828d33705a1d9b90a4f1a5783c3"
+
+[conda-packages.linux-arm64."libopenvino-paddle-frontend-2026.0.0-h558496d_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-paddle-frontend-2026.0.0-h558496d_1.conda"
+checksum = "sha256:9e04b6c6b370e46bee7306afc9bc76e725042e981102f4c7b6b697b061c7324a"
+
+[conda-packages.linux-arm64."libopenvino-pytorch-frontend-2026.0.0-hfae3067_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-pytorch-frontend-2026.0.0-hfae3067_1.conda"
+checksum = "sha256:e62d016274d9aeae8033a37cd742162637ca37cd10a5d436934c2709c58240f2"
+
+[conda-packages.linux-arm64."libopenvino-tensorflow-frontend-2026.0.0-h2cb6e3c_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-tensorflow-frontend-2026.0.0-h2cb6e3c_1.conda"
+checksum = "sha256:f4ecfddd9583fa475e2e637ac9226b6ae20482abda53bf4339a29407e6c05cb3"
+
+[conda-packages.linux-arm64."libopenvino-tensorflow-lite-frontend-2026.0.0-hfae3067_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-tensorflow-lite-frontend-2026.0.0-hfae3067_1.conda"
+checksum = "sha256:b0f32488fd11cd8ed563ad01934360df383f720a2adecf6d36aa3ea2565baab7"
+
+[conda-packages.linux-arm64."libopus-1.6.1-h29ee22c_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopus-1.6.1-h29ee22c_1.conda"
+checksum = "sha256:ce6c01e43bbb170a23189e69d734a50393c19d017aebdbe675b6d3f83f5e51d6"
+
+[conda-packages.linux-arm64."libpango-1.58.2-h1a0baab_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libpango-1.58.2-h1a0baab_3.conda"
+checksum = "sha256:309b595bfa26d3a3239e3a8ac2b4334924c62131107af0e1797d41d186273119"
+
+[conda-packages.linux-arm64."libpango-devel-1.58.2-h12dfbc4_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libpango-devel-1.58.2-h12dfbc4_3.conda"
+checksum = "sha256:b77649aba8d7bf292b76774008da0b369a01f07fa9ca9ac3bc2fa38ee8b91743"
+
+[conda-packages.linux-arm64."libpciaccess-0.19-he30d5cf_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libpciaccess-0.19-he30d5cf_1.conda"
+checksum = "sha256:2161dacebeb075187f20ba35529297e7d4f6d456a89c4474062782436dbe3735"
+
+[conda-packages.linux-arm64."libplacebo-7.351.0-h07e46df_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libplacebo-7.351.0-h07e46df_2.conda"
+checksum = "sha256:33952d38825355c13da47ed5439c6d17a4855e2adbd737e2b4dfd5a6377df9a6"
+
+[conda-packages.linux-arm64."libpng-1.6.59-hf9b7768_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libpng-1.6.59-hf9b7768_0.conda"
+checksum = "sha256:11a8f519c148e9ce968b78ee718965a1166af135321e1803941ee6f92bd5862c"
+
+[conda-packages.linux-arm64."libprotobuf-6.33.5-h084db60_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libprotobuf-6.33.5-h084db60_2.conda"
+checksum = "sha256:9eb0976abcb468898c496d1eea2368e38d774bf637bf78c907636e82252d83bc"
+
+[conda-packages.linux-arm64."librsvg-2.62.4-ha90e91f_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/librsvg-2.62.4-ha90e91f_0.conda"
+checksum = "sha256:4692f158b2a2e79f299904e0d3ce91a0b05a58c243748bef78d9d08bf4c38348"
+
+[conda-packages.linux-arm64."libsndfile-1.2.2-h30591a0_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libsndfile-1.2.2-h30591a0_2.conda"
+checksum = "sha256:f0b6844c09cdec608ca504bd97c5d64a5596a25f66ad806381f9d63dfc89e432"
+
+[conda-packages.linux-arm64."libstdcxx-16.2.0-hef695bb_7@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libstdcxx-16.2.0-hef695bb_7.conda"
+checksum = "sha256:b241a3acfa9cdb1359112864a1241225533c92642de3000d52ae65ef5d3a9786"
+
+[conda-packages.linux-arm64."libstdcxx-ng-16.2.0-hdbbeba8_7@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libstdcxx-ng-16.2.0-hdbbeba8_7.conda"
+checksum = "sha256:cfe644e4cf78302e605f7dc1cfa23ee4edabf5b72f84c92436f5f51c3003542c"
+
+[conda-packages.linux-arm64."libsystemd0-262.2-hd1ea486_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libsystemd0-262.2-hd1ea486_2.conda"
+checksum = "sha256:640ed30954b57d65bd53f759c9ea8109227bf60388746dcf023fd886fac04ce7"
+
+[conda-packages.linux-arm64."libtiff-4.7.2-he0136db_4@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libtiff-4.7.2-he0136db_4.conda"
+checksum = "sha256:19ac87288c3f98efca1e0d2865440cbb9601bc7a2840d1adfeb355f9bcaabbe8"
+
+[conda-packages.linux-arm64."libudev1-262.2-hd1ea486_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libudev1-262.2-hd1ea486_2.conda"
+checksum = "sha256:ed2b198d58b7012d8548aadae4b04724fedfa2c309e5936d450859ce23676452"
+
+[conda-packages.linux-arm64."libunwind-1.8.3-hd468758_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libunwind-1.8.3-hd468758_1.conda"
+checksum = "sha256:37c3a2c7bb0d5c722de5bfbbc162fe28be1a37030f6200a0f601c5761d97ea28"
+
+[conda-packages.linux-arm64."liburing-2.15-h45ce4d5_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/liburing-2.15-h45ce4d5_1.conda"
+checksum = "sha256:0e0cfceefe181d7e8bb4ce46aee333e239ea84f18ce0993e496a9c36f60000c8"
+
+[conda-packages.linux-arm64."libusb-1.0.30-h25c9a66_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libusb-1.0.30-h25c9a66_1.conda"
+checksum = "sha256:4f676d96d38ff1be9c4e772ae78c74caf7aa260e1280d30533f931067031451f"
+
+[conda-packages.linux-arm64."libuuid-2.42.4-hd6fdeab_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libuuid-2.42.4-hd6fdeab_1.conda"
+checksum = "sha256:66d4d6201d52b4e3679dcfcc73658902a1cfb1a096f9d72a7b2d93d78e13948a"
+
+[conda-packages.linux-arm64."libvorbis-1.3.7-h7ac5ae9_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libvorbis-1.3.7-h7ac5ae9_2.conda"
+checksum = "sha256:066708ca7179a1c6e5639d015de7ed6e432b93ad50525843db67d57eb1ba1faf"
+
+[conda-packages.linux-arm64."libvpx-1.15.2-h4154aff_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libvpx-1.15.2-h4154aff_1.conda"
+checksum = "sha256:ee8718715a6191cba72a4517db535c42c64de0ce66ff95700dc28dcf89f34866"
+
+[conda-packages.linux-arm64."libvulkan-loader-1.4.363.0-h1a77ef7_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libvulkan-loader-1.4.363.0-h1a77ef7_0.conda"
+checksum = "sha256:0258993453280e6571d266185a82dcca9ec36025c4f4bbf9ee7809f91c159704"
+
+[conda-packages.linux-arm64."libwebp-base-1.6.0-ha2e29f5_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libwebp-base-1.6.0-ha2e29f5_1.conda"
+checksum = "sha256:4c64e6843d64876d054a28ecbab70abdf145da3c2cbdaa4a43db26cdf0fd760b"
+
+[conda-packages.linux-arm64."libxcb-1.17.0-h3f04742_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libxcb-1.17.0-h3f04742_3.conda"
+checksum = "sha256:946a799e25b9e43553ae827e6559b452b733c69f0478f9fd12bb4919b598e4b3"
+
+[conda-packages.linux-arm64."libxkbcommon-1.13.2-hcfc8558_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libxkbcommon-1.13.2-hcfc8558_2.conda"
+checksum = "sha256:f3ba238e74d7da4638e6b5191f39fbe7e43ce0662a8144d1dc0999eab3286917"
+
+[conda-packages.linux-arm64."libxml2-16-2.15.4-h1184b48_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libxml2-16-2.15.4-h1184b48_2.conda"
+checksum = "sha256:c6bb31369b235a3a5916cffb29ef2e1ced72be5429d4aa88a6bf51c9c4254459"
+
+[conda-packages.linux-arm64."libxml2-2.15.4-h5963a33_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libxml2-2.15.4-h5963a33_2.conda"
+checksum = "sha256:373bf71fd12b519a8132b5337c828d57fbec6d76de45a07e265b56659b8ea08e"
+
+[conda-packages.linux-arm64."libzlib-1.3.2-hef77f89_4@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libzlib-1.3.2-hef77f89_4.conda"
+checksum = "sha256:faeb5886b73b781af423464b431bdcf30aa2c59cda04f9861a7c404b5d1769bf"
+
+[conda-packages.linux-arm64."mpg123-1.32.9-h2b27223_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/mpg123-1.32.9-h2b27223_0.conda"
+checksum = "sha256:ba1db90daae7e13aa3974a298ad4f215acb1202505e0b945e76178cb5af6d76e"
+
+[conda-packages.linux-arm64."openh264-2.6.0-h71d5e59_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/openh264-2.6.0-h71d5e59_2.conda"
+checksum = "sha256:36bb8c4b5533e73782c047f6f1d1bd6239e2613b6451fc6c3d7d7b9ddc27959b"
+
+[conda-packages.linux-arm64."openssl-3.6.5-he6ad1d5_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/openssl-3.6.5-he6ad1d5_0.conda"
+checksum = "sha256:238136f1df197ecd89bafd728a34d0642176f3170423d13d8276746d675a9485"
+
+[conda-packages.linux-arm64."pango-1.58.2-ha8baf52_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pango-1.58.2-ha8baf52_3.conda"
+checksum = "sha256:2c85bd0810c46656d518ec8359a1eca95505ea3c2048bbfdac17e2b9876ded16"
+
+[conda-packages.linux-arm64."pcre2-10.49-he574923_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pcre2-10.49-he574923_0.conda"
+checksum = "sha256:2c01cc846cfd629ade4792e38e9880266077fc9ffc2c6724016008541893888d"
+
+[conda-packages.linux-arm64."pixman-0.46.4-h7ac5ae9_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pixman-0.46.4-h7ac5ae9_3.conda"
+checksum = "sha256:ed718d35c744ceef33063b5686f27b4b8d30d4065485e24efafb248658ee83b5"
+
+[conda-packages.linux-arm64."pthread-stubs-0.4-h5bc82ec_1004@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pthread-stubs-0.4-h5bc82ec_1004.conda"
+checksum = "sha256:c66ea2c8f64b815b24344340a8a9d62152359dbf48a6151b1f282fdf35204d83"
+
+[conda-packages.linux-arm64."pugixml-1.15-h6ef32b0_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pugixml-1.15-h6ef32b0_0.conda"
+checksum = "sha256:adc17205a87e064508d809fe5542b7cf49f9b9a458418f8448e2fc895fcd04f3"
+
+[conda-packages.linux-arm64."pulseaudio-client-17.0-hcdf0bd4_4@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pulseaudio-client-17.0-hcdf0bd4_4.conda"
+checksum = "sha256:95492d8a94c8b976cda618b814008e0359f8477c8ba59e8ad7ff58f6a58aa91f"
+
+[conda-packages.linux-arm64."sdl2-2.32.56-h4125222_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/sdl2-2.32.56-h4125222_1.conda"
+checksum = "sha256:c5eecba0aa168feba026961e530cfee24a7c535265564c02877722871e7b0360"
+
+[conda-packages.linux-arm64."sdl3-3.4.22-h1a7223b_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/sdl3-3.4.22-h1a7223b_0.conda"
+checksum = "sha256:ca193e5f503d8e26ac575e1a7796d736a49dd0e2176bc387751a4d0fdf64366d"
+
+[conda-packages.linux-arm64."shaderc-2025.5-hfeb5c2c_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/shaderc-2025.5-hfeb5c2c_1.conda"
+checksum = "sha256:bf3f47847832e33acbcb7a1aba948f3b574979ad2a91f2ebdc9fc685c09433db"
+
+[conda-packages.linux-arm64."snappy-1.2.2-h7d29b6f_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/snappy-1.2.2-h7d29b6f_2.conda"
+checksum = "sha256:195f2b5df5607b117aab69817cc1610ac61be09b73f33af05bd44dc7711dbd53"
+
+[conda-packages.linux-arm64."spirv-tools-2026.4-hde6636f_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/spirv-tools-2026.4-hde6636f_2.conda"
+checksum = "sha256:d058bbe500b0ef6c894762a459b51cf538d8012c1083b1fa373b3a9432f91f91"
+
+[conda-packages.linux-arm64."svt-av1-4.0.1-hfae3067_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/svt-av1-4.0.1-hfae3067_0.conda"
+checksum = "sha256:6518e4575e83e38b07460f504b6467124f9a16e4d368af42ca54a69603002078"
+
+[conda-packages.linux-arm64."tbb-2023.2.0-hdaecc9b_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/tbb-2023.2.0-hdaecc9b_0.conda"
+checksum = "sha256:d9f85e3a826b655c6188e5f30ef17c32835d702c9bfc5a69379ea748f23f65f0"
+
+[conda-packages.linux-arm64."tcm-1.6.0-hdaecc9b_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/tcm-1.6.0-hdaecc9b_0.conda"
+checksum = "sha256:1a57144ce4daa5a606464c33d35a057a54d746525eeff16b4b575ae2bb556f62"
+
+[conda-packages.linux-arm64."wayland-1.26.0-h637a836_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/wayland-1.26.0-h637a836_2.conda"
+checksum = "sha256:0692327145e39b3484382c2b069003b08398e961575bb6d35d3246f1cafa5d58"
+
+[conda-packages.linux-arm64."x264-1!164.3095-pl5321hac29afa_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/x264-1!164.3095-pl5321hac29afa_3.conda"
+checksum = "sha256:1b72d27e582716b9649e98852418b008dd8349513ea0c32bb780391c83407fdf"
+
+[conda-packages.linux-arm64."x265-3.5-hfb1330e_4@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/x265-3.5-hfb1330e_4.conda"
+checksum = "sha256:3ba4a9842bd1743fe9bb9db4cad22ef1740c9923f2b1d8b61e6fa70cf20368ce"
+
+[conda-packages.linux-arm64."xkeyboard-config-2.48-h8c2e508_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xkeyboard-config-2.48-h8c2e508_1.conda"
+checksum = "sha256:cb63682d437b4999896a215c755518514a5cd581de097f012167ae47d63478b7"
+
+[conda-packages.linux-arm64."xorg-libice-1.1.2-h80f16a2_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libice-1.1.2-h80f16a2_0.conda"
+checksum = "sha256:e56bb636aefe3503a53520a0b7f3737f3a26fe0accf0befffc24d1c0ddd27008"
+
+[conda-packages.linux-arm64."xorg-libsm-1.2.6-hf23e593_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libsm-1.2.6-hf23e593_1.conda"
+checksum = "sha256:4978f89a764b54dc8be7a115b2d57f570f793243f3227653232742ce0946101b"
+
+[conda-packages.linux-arm64."xorg-libx11-1.8.14-h3f04742_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libx11-1.8.14-h3f04742_0.conda"
+checksum = "sha256:233129520952cb5b5725aa5e0f76f5dfa3c16575131ecd0373fc20c11ddd4b5b"
+
+[conda-packages.linux-arm64."xorg-libxau-1.0.12-h5bc82ec_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxau-1.0.12-h5bc82ec_2.conda"
+checksum = "sha256:6b22ffc0137003b41d44db995a3536737e2a2c854c8ed55c8a4eb6377d502abf"
+
+[conda-packages.linux-arm64."xorg-libxcursor-1.2.3-h5bc82ec_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxcursor-1.2.3-h5bc82ec_1.conda"
+checksum = "sha256:848f626a423bba7700e1ceb4890ecc99a899a823e7144ee4fc352f5a7611a47f"
+
+[conda-packages.linux-arm64."xorg-libxdmcp-1.1.5-h5bc82ec_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxdmcp-1.1.5-h5bc82ec_2.conda"
+checksum = "sha256:db2b37227a888d23269855409a9b2179e493c59f2ec9ee2071bf3fd198767ffd"
+
+[conda-packages.linux-arm64."xorg-libxext-1.3.7-h5bc82ec_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxext-1.3.7-h5bc82ec_1.conda"
+checksum = "sha256:e2cc4ba2b5291710f9ae3e88d917d778ce7911262450e673ba8a597a5d43490a"
+
+[conda-packages.linux-arm64."xorg-libxfixes-6.0.2-h5bc82ec_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxfixes-6.0.2-h5bc82ec_1.conda"
+checksum = "sha256:fc432dbef14598e2fd283760c2a14536472c2441986264308b4cc1877a263e00"
+
+[conda-packages.linux-arm64."xorg-libxi-1.8.4-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxi-1.8.4-h5bc82ec_0.conda"
+checksum = "sha256:73ea27a634ab205a224500cd41a825584a6cf0df44bb91be74b5374463fa796e"
+
+[conda-packages.linux-arm64."xorg-libxrandr-1.5.5-h5bc82ec_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxrandr-1.5.5-h5bc82ec_1.conda"
+checksum = "sha256:f2461efa138a03d25c4cff337e9db52c762ae93ab426f578234a2ea1cac50eb5"
+
+[conda-packages.linux-arm64."xorg-libxrender-0.9.13-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxrender-0.9.13-h5bc82ec_0.conda"
+checksum = "sha256:fc8a9ff04d1f2a83cc230cacccd3253a09e76e10a351bc5d0d1c880dec6fe639"
+
+[conda-packages.linux-arm64."xorg-libxscrnsaver-1.2.4-h86ecc28_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxscrnsaver-1.2.4-h86ecc28_0.conda"
+checksum = "sha256:ab88b1533e7498baeb00cbda50c899a6fe73eaee14df32c57b8ad3f2a0b3cc26"
+
+[conda-packages.linux-arm64."xorg-libxtst-1.2.6-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxtst-1.2.6-h5bc82ec_0.conda"
+checksum = "sha256:fb783690e69a901f57cd564ad5de9b8f490c6dcf36620205ef9435a0da162b33"
+
+[conda-packages.linux-arm64."zstd-1.6.0-hb4c5c4e_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/zstd-1.6.0-hb4c5c4e_0.conda"
+checksum = "sha256:83e2fd368c85e72a3adf112eb048c1fca00c50596149e2b614ab8fa12a043f4c"
+
+[conda-packages.linux-arm64-musl."_openmp_mutex-4.5-20_gnu@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/_openmp_mutex-4.5-20_gnu.conda"
+checksum = "sha256:a2527b1d81792a0ccd2c05850960df119c2b6d8f5fdec97f2db7d25dc23b1068"
+
+[conda-packages.linux-arm64-musl."alsa-lib-1.2.16.1-h5bc82ec_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/alsa-lib-1.2.16.1-h5bc82ec_1.conda"
+checksum = "sha256:ac5d76b14009cd6591f39dd4e07ea641a91bb3759889fed34f7750e7a7e9a929"
+
+[conda-packages.linux-arm64-musl."aom-3.9.1-hcccb83c_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/aom-3.9.1-hcccb83c_0.conda"
+checksum = "sha256:ac438ce5d3d3673a9188b535fc7cda413b479f0d52536aeeac1bd82faa656ea0"
+
+[conda-packages.linux-arm64-musl."bzip2-1.0.8-h4777abc_10@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/bzip2-1.0.8-h4777abc_10.conda"
+checksum = "sha256:24eacc8a20fd7c4616566178562bef7f9344eb4a8700cfc3180fa75a6ff9d39f"
+
+[conda-packages.linux-arm64-musl."ca-certificates-2026.11.20-hbd8a1cb_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/ca-certificates-2026.11.20-hbd8a1cb_0.conda"
+checksum = "sha256:8c104262bf331b14478e36c6cedd63b558d4b7ff96f218742a91878353edeed1"
+
+[conda-packages.linux-arm64-musl."cairo-1.18.6-h3a60bb3_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/cairo-1.18.6-h3a60bb3_2.conda"
+checksum = "sha256:5e49e97586b2a20b45f5cb35e9a61032b1e8cc0a08426b69a58e016a78adc1bb"
+
+[conda-packages.linux-arm64-musl."dav1d-1.2.1-h31becfc_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/dav1d-1.2.1-h31becfc_0.conda"
+checksum = "sha256:33fe66d025cf5bac7745196d1a3dd7a437abcf2dbce66043e9745218169f7e17"
+
+[conda-packages.linux-arm64-musl."dbus-1.16.2-h5208175_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/dbus-1.16.2-h5208175_2.conda"
+checksum = "sha256:c5ba09c967c1fd7706f12a58f211558e73a140749abe4fc890db17d6cd7e7870"
+
+[conda-packages.linux-arm64-musl."font-ttf-dejavu-sans-mono-2.37-hab24e00_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-dejavu-sans-mono-2.37-hab24e00_0.tar.bz2"
+checksum = "sha256:58d7f40d2940dd0a8aa28651239adbf5613254df0f75789919c4e6762054403b"
+
+[conda-packages.linux-arm64-musl."font-ttf-inconsolata-3.000-h77eed37_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-inconsolata-3.000-h77eed37_0.tar.bz2"
+checksum = "sha256:c52a29fdac682c20d252facc50f01e7c2e7ceac52aa9817aaf0bb83f7559ec5c"
+
+[conda-packages.linux-arm64-musl."font-ttf-source-code-pro-2.038-h77eed37_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-source-code-pro-2.038-h77eed37_0.tar.bz2"
+checksum = "sha256:00925c8c055a2275614b4d983e1df637245e19058d79fc7dd1a93b8d9fb4b139"
+
+[conda-packages.linux-arm64-musl."font-ttf-ubuntu-0.83-h77eed37_4@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-ubuntu-0.83-h77eed37_4.conda"
+checksum = "sha256:a7384ac883b1acf492fd1aef27431f0f1a647bbb8b5709a1bfab11b0a765f5e5"
+
+[conda-packages.linux-arm64-musl."fontconfig-2.18.4-ha4b22b4_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/fontconfig-2.18.4-ha4b22b4_0.conda"
+checksum = "sha256:8453f5225903af2468ae479c1ba421dc6de64a22f9d67a2771dfd8536ce44d1d"
+
+[conda-packages.linux-arm64-musl."fonts-conda-ecosystem-1-0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/fonts-conda-ecosystem-1-0.tar.bz2"
+checksum = "sha256:a997f2f1921bb9c9d76e6fa2f6b408b7fa549edd349a77639c9fe7a23ea93e61"
+
+[conda-packages.linux-arm64-musl."fonts-conda-forge-1-hc364b38_1@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/fonts-conda-forge-1-hc364b38_1.conda"
+checksum = "sha256:54eea8469786bc2291cc40bca5f46438d3e062a399e8f53f013b6a9f50e98333"
+
+[conda-packages.linux-arm64-musl."freetype-2.15.0-h8af1aa0_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/freetype-2.15.0-h8af1aa0_0.conda"
+checksum = "sha256:19968af076d092faeb9015bd4a1311bd84f0825d3ceb6affb2ede94e63889c3a"
+
+[conda-packages.linux-arm64-musl."fribidi-1.0.18-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/fribidi-1.0.18-h5bc82ec_0.conda"
+checksum = "sha256:775ac859c1f7bfa35a1da605c4432f46aefaa933e910f147b52eb47d59e4e0df"
+
+[conda-packages.linux-arm64-musl."gdk-pixbuf-2.44.8-h1aafd37_4@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/gdk-pixbuf-2.44.8-h1aafd37_4.conda"
+checksum = "sha256:237f26dca406d0fe646cf5f68b315136f74351bf06c620b1f83adc97301802bf"
+
+[conda-packages.linux-arm64-musl."glslang-16.7.0-ha162a40_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/glslang-16.7.0-ha162a40_0.conda"
+checksum = "sha256:a2ee8a914bde6235852045185f03bce4596f5b1a7a179012c92997d17a216d06"
+
+[conda-packages.linux-arm64-musl."gmp-6.3.0-h4d6b352_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/gmp-6.3.0-h4d6b352_3.conda"
+checksum = "sha256:ab165962a7316f269a7bde936aa442bf69f0fed97a497e63ec28f366b4999037"
+
+[conda-packages.linux-arm64-musl."graphite2-1.3.15-h7ac5ae9_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/graphite2-1.3.15-h7ac5ae9_1.conda"
+checksum = "sha256:5be01914b445dfbde85a4751b1d12b331740e7af68a86e4ef6313ab38a870fdd"
+
+[conda-packages.linux-arm64-musl."harfbuzz-15.2.0-h8af1aa0_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/harfbuzz-15.2.0-h8af1aa0_0.conda"
+checksum = "sha256:8752bbe308d190855c311723462b1f281bb48bcfe76235d69a13a7c2882b9758"
+
+[conda-packages.linux-arm64-musl."icu-79.1-py313h6ffeb17_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/icu-79.1-py313h6ffeb17_0.conda"
+checksum = "sha256:3a9980bb831de258c56d6861fb7bc5aeaadb7cbc143a684b56b1d178dc9a24e9"
+
+[conda-packages.linux-arm64-musl."lame-3.100-h4e544f5_1003@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/lame-3.100-h4e544f5_1003.tar.bz2"
+checksum = "sha256:2502904a42df6d94bd743f7b73915415391dd6d31d5f50cb57c0a54a108e7b0a"
+
+[conda-packages.linux-arm64-musl."lcms2-2.20-h137c43b_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/lcms2-2.20-h137c43b_0.conda"
+checksum = "sha256:a290aca8d241587bff48c8b5b31f2682f3b2d83f5f587aad17af07d5e5b16182"
+
+[conda-packages.linux-arm64-musl."lerc-4.3.0-h0e9b339_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/lerc-4.3.0-h0e9b339_0.conda"
+checksum = "sha256:1a4dc695b608c9ca12d15b2566230f0b3798701810b2e1c27d7acdde42a60f7b"
+
+[conda-packages.linux-arm64-musl."libabseil-20260107.1-cxx17_h6983b43_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libabseil-20260107.1-cxx17_h6983b43_0.conda"
+checksum = "sha256:37675140819e10235a8ff342cb09f688f843ac390b64856d8e230700bbd7d5aa"
+
+[conda-packages.linux-arm64-musl."libass-0.17.4-hcfe818d_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libass-0.17.4-hcfe818d_0.conda"
+checksum = "sha256:cb19ad0b8f9cb469c78d26af9c49c790e5f746bb8a348ec10b681a98f05d1dc7"
+
+[conda-packages.linux-arm64-musl."libbrotlicommon-1.2.1-h384ecca_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libbrotlicommon-1.2.1-h384ecca_1.conda"
+checksum = "sha256:f2fdfc09d04a4d2c705d931615955ef7b0e03e4c3e2a96b8cbacf9bdfd9b44b6"
+
+[conda-packages.linux-arm64-musl."libbrotlidec-1.2.1-h011f0d3_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libbrotlidec-1.2.1-h011f0d3_1.conda"
+checksum = "sha256:204d6f6722074f8fe4f37e9e20eaa8101b3f9127faa43d3d53e4817cf96600df"
+
+[conda-packages.linux-arm64-musl."libbrotlienc-1.2.1-hb247b97_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libbrotlienc-1.2.1-hb247b97_1.conda"
+checksum = "sha256:7961cb255ff5f77d27eae14406467c3cb0f0eaec1a6c13050879f3b125ce9774"
+
+[conda-packages.linux-arm64-musl."libcap-2.78-hfcc8634_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libcap-2.78-hfcc8634_1.conda"
+checksum = "sha256:6487e7644d062e18d389c11a9a3183e5a71c2652d05fdd88dbd063ad09f7ad4b"
+
+[conda-packages.linux-arm64-musl."libdeflate-1.27-h479e24b_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libdeflate-1.27-h479e24b_0.conda"
+checksum = "sha256:e603b0528f0bb8213d8e4716dad7545d2c150b37f0ca1bcc72698857457f1357"
+
+[conda-packages.linux-arm64-musl."libdovi-3.4.0-h286a8f0_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libdovi-3.4.0-h286a8f0_1.conda"
+checksum = "sha256:c251cd0dd3bb01f73d506b77375eae7a02400ee695aac989045a5b30b2ca8317"
+
+[conda-packages.linux-arm64-musl."libdrm-2.4.134-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libdrm-2.4.134-h5bc82ec_0.conda"
+checksum = "sha256:6803265ffd7a71fe1f7799bf5fbd0e8d9ca5e5eacf585641e1aa5598e35b2132"
+
+[conda-packages.linux-arm64-musl."libegl-1.7.0-hd24410f_5@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libegl-1.7.0-hd24410f_5.conda"
+checksum = "sha256:8d80ccab2fd622ae38931691c27952e56a5d3007ff920efd9f3ff52e2c81a251"
+
+[conda-packages.linux-arm64-musl."libexpat-2.11.0-h4154aff_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libexpat-2.11.0-h4154aff_0.conda"
+checksum = "sha256:7366ffd7532a5b4698267a0b7f1aee3204aa0755d2dd2b0e6109e7e2958c9c57"
+
+[conda-packages.linux-arm64-musl."libffi-3.7.0-hdaad0be_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libffi-3.7.0-hdaad0be_1.conda"
+checksum = "sha256:b1879d78b622c5f4817fd6d77fe7ae3ab7b501542e3c2f4ac77198c54c62c189"
+
+[conda-packages.linux-arm64-musl."libflac-1.5.0-he9c94f4_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libflac-1.5.0-he9c94f4_1.conda"
+checksum = "sha256:175cdc1865c3d6becc87e96bf44010a8e14f3021600ddad59417ed36e677b1ea"
+
+[conda-packages.linux-arm64-musl."libfreetype-2.15.0-h8af1aa0_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libfreetype-2.15.0-h8af1aa0_0.conda"
+checksum = "sha256:9e7500cf82fe7d56b4897dda506a1c0a47bc3804759fedfa8d50c5297086c955"
+
+[conda-packages.linux-arm64-musl."libfreetype6-2.15.0-h9cc7050_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libfreetype6-2.15.0-h9cc7050_0.conda"
+checksum = "sha256:3c90642318e021ffc241670f040a7699c23ca20a75ec4c64d60e09adcd336d35"
+
+[conda-packages.linux-arm64-musl."libgcc-16.2.0-h205dda4_7@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libgcc-16.2.0-h205dda4_7.conda"
+checksum = "sha256:eae7a3449d5a3b5351c5427137c076cc3fc826645c7bfc42dc10772b783826f1"
+
+[conda-packages.linux-arm64-musl."libgcc-ng-16.2.0-he9431aa_7@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libgcc-ng-16.2.0-he9431aa_7.conda"
+checksum = "sha256:d7502682cfce6f51aabd40bba63cd6b46db3d3e4b67abdb00f54ae72332523db"
+
+[conda-packages.linux-arm64-musl."libgl-1.7.0-hd24410f_5@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libgl-1.7.0-hd24410f_5.conda"
+checksum = "sha256:f1814f83ebb510cd51147fa1578b7c77eaefcca3b1ce5e32c48b62c114e39de6"
+
+[conda-packages.linux-arm64-musl."libglib-2.90.2-h417b6b3_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libglib-2.90.2-h417b6b3_0.conda"
+checksum = "sha256:27a7380421ce5e8b8c6dd6aca862c24bff00c6bb17cefcc0f0fc58c543bf42bf"
+
+[conda-packages.linux-arm64-musl."libglvnd-1.7.0-hd24410f_5@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libglvnd-1.7.0-hd24410f_5.conda"
+checksum = "sha256:3d9447104ba1611cffbef1ce209a07f516db2eba0ed76d5af84fc344549b1fa1"
+
+[conda-packages.linux-arm64-musl."libglx-1.7.0-hd24410f_5@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libglx-1.7.0-hd24410f_5.conda"
+checksum = "sha256:4440c7ae251efa83bb7bc0d3fd25ba901640cc712b1284c75d7b8333e1c4b62e"
+
+[conda-packages.linux-arm64-musl."libgomp-16.2.0-h8acb6b2_7@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libgomp-16.2.0-h8acb6b2_7.conda"
+checksum = "sha256:4406fd67c5beeb99b9372f9bf07aa3e40ca141e337eceebac3ff64aa72799494"
+
+[conda-packages.linux-arm64-musl."libharfbuzz-15.2.0-h6547967_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libharfbuzz-15.2.0-h6547967_0.conda"
+checksum = "sha256:bed88295d0786503ad25d1f9efe74d2e8406d8e65e1271f6785b4bafb693e40a"
+
+[conda-packages.linux-arm64-musl."libharfbuzz-devel-15.2.0-h6547967_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libharfbuzz-devel-15.2.0-h6547967_0.conda"
+checksum = "sha256:817118d5c651207bf72396c0ef156d65728e11ef1f6ff066a05ffa5d43888952"
+
+[conda-packages.linux-arm64-musl."libhwloc-2.15.0-default_h6575321_1001@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libhwloc-2.15.0-default_h6575321_1001.conda"
+checksum = "sha256:4a916054702b44f515f9002dad7dfc8626f7f09ab262a36782b3be63fd89407f"
+
+[conda-packages.linux-arm64-musl."libhwy-1.4.0-h996897a_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libhwy-1.4.0-h996897a_2.conda"
+checksum = "sha256:def8477d34b7c6bc50ed4636c715f5401eda268473dee4fe2944123f8543e66e"
+
+[conda-packages.linux-arm64-musl."libiconv-1.18-h1ea5142_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libiconv-1.18-h1ea5142_3.conda"
+checksum = "sha256:d22c666eb887afd2119aac2110e23a0e817e9391bda99293421f7c46dab1564c"
+
+[conda-packages.linux-arm64-musl."libjpeg-turbo-3.2.1-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libjpeg-turbo-3.2.1-h5bc82ec_0.conda"
+checksum = "sha256:7282bf482155fac749a1a67e86bfa542688e316d165abc98f54ba957c32dd2ce"
+
+[conda-packages.linux-arm64-musl."libjxl-0.11.2-hbae46ee_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libjxl-0.11.2-hbae46ee_1.conda"
+checksum = "sha256:237bbfa18c4f245a24000c12924d61a9e54f7e6f689f405c0dc8e188a40de890"
+
+[conda-packages.linux-arm64-musl."liblzma-5.8.5-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/liblzma-5.8.5-h5bc82ec_0.conda"
+checksum = "sha256:f7514ec0062c4515e503084d4bfdc9ce0e4d53ba12b2e4321ee7e700f70d4dcb"
+
+[conda-packages.linux-arm64-musl."libogg-1.3.5-h8c2e508_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libogg-1.3.5-h8c2e508_2.conda"
+checksum = "sha256:9d895fbb93f9ab5338594236d1b1f1c05b75a0ec628ff4ddc97493d112511027"
+
+[conda-packages.linux-arm64-musl."libopenvino-2026.0.0-h1915271_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-2026.0.0-h1915271_1.conda"
+checksum = "sha256:6f8558cc4ee4d490db88640e71d3f79fa7552701d91c09ad6f1371dadb9bd3f1"
+
+[conda-packages.linux-arm64-musl."libopenvino-arm-cpu-plugin-2026.0.0-h1915271_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-arm-cpu-plugin-2026.0.0-h1915271_1.conda"
+checksum = "sha256:8fff4375f324bdf8a3fe20c489710b692340007b7af2da1d14f6832990c24891"
+
+[conda-packages.linux-arm64-musl."libopenvino-auto-batch-plugin-2026.0.0-h3d5001d_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-auto-batch-plugin-2026.0.0-h3d5001d_1.conda"
+checksum = "sha256:da7926f66318e539c9f20c2f5f3719a5ba663c6b9d5471e5223d290450219748"
+
+[conda-packages.linux-arm64-musl."libopenvino-auto-plugin-2026.0.0-h3d5001d_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-auto-plugin-2026.0.0-h3d5001d_1.conda"
+checksum = "sha256:20f1958e160c64f3d207f1dbdb6960cc5642070a472bebffc0d587b2f6429033"
+
+[conda-packages.linux-arm64-musl."libopenvino-hetero-plugin-2026.0.0-he07c6df_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-hetero-plugin-2026.0.0-he07c6df_1.conda"
+checksum = "sha256:3778ea3887c9a9300761e3f39ce86976746a35aa1392a4b76e4e4d3ce9e095b4"
+
+[conda-packages.linux-arm64-musl."libopenvino-ir-frontend-2026.0.0-he07c6df_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-ir-frontend-2026.0.0-he07c6df_1.conda"
+checksum = "sha256:5d191b9d29fb2bbaca95bcd7325fbc3329c1049eccda4b84cfd79c64d4b6dc83"
+
+[conda-packages.linux-arm64-musl."libopenvino-onnx-frontend-2026.0.0-h558496d_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-onnx-frontend-2026.0.0-h558496d_1.conda"
+checksum = "sha256:9496ef9b24c3dcf3dda58a11360095fdd427d828d33705a1d9b90a4f1a5783c3"
+
+[conda-packages.linux-arm64-musl."libopenvino-paddle-frontend-2026.0.0-h558496d_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-paddle-frontend-2026.0.0-h558496d_1.conda"
+checksum = "sha256:9e04b6c6b370e46bee7306afc9bc76e725042e981102f4c7b6b697b061c7324a"
+
+[conda-packages.linux-arm64-musl."libopenvino-pytorch-frontend-2026.0.0-hfae3067_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-pytorch-frontend-2026.0.0-hfae3067_1.conda"
+checksum = "sha256:e62d016274d9aeae8033a37cd742162637ca37cd10a5d436934c2709c58240f2"
+
+[conda-packages.linux-arm64-musl."libopenvino-tensorflow-frontend-2026.0.0-h2cb6e3c_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-tensorflow-frontend-2026.0.0-h2cb6e3c_1.conda"
+checksum = "sha256:f4ecfddd9583fa475e2e637ac9226b6ae20482abda53bf4339a29407e6c05cb3"
+
+[conda-packages.linux-arm64-musl."libopenvino-tensorflow-lite-frontend-2026.0.0-hfae3067_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopenvino-tensorflow-lite-frontend-2026.0.0-hfae3067_1.conda"
+checksum = "sha256:b0f32488fd11cd8ed563ad01934360df383f720a2adecf6d36aa3ea2565baab7"
+
+[conda-packages.linux-arm64-musl."libopus-1.6.1-h29ee22c_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libopus-1.6.1-h29ee22c_1.conda"
+checksum = "sha256:ce6c01e43bbb170a23189e69d734a50393c19d017aebdbe675b6d3f83f5e51d6"
+
+[conda-packages.linux-arm64-musl."libpango-1.58.2-h1a0baab_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libpango-1.58.2-h1a0baab_3.conda"
+checksum = "sha256:309b595bfa26d3a3239e3a8ac2b4334924c62131107af0e1797d41d186273119"
+
+[conda-packages.linux-arm64-musl."libpango-devel-1.58.2-h12dfbc4_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libpango-devel-1.58.2-h12dfbc4_3.conda"
+checksum = "sha256:b77649aba8d7bf292b76774008da0b369a01f07fa9ca9ac3bc2fa38ee8b91743"
+
+[conda-packages.linux-arm64-musl."libpciaccess-0.19-he30d5cf_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libpciaccess-0.19-he30d5cf_1.conda"
+checksum = "sha256:2161dacebeb075187f20ba35529297e7d4f6d456a89c4474062782436dbe3735"
+
+[conda-packages.linux-arm64-musl."libplacebo-7.351.0-h07e46df_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libplacebo-7.351.0-h07e46df_2.conda"
+checksum = "sha256:33952d38825355c13da47ed5439c6d17a4855e2adbd737e2b4dfd5a6377df9a6"
+
+[conda-packages.linux-arm64-musl."libpng-1.6.59-hf9b7768_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libpng-1.6.59-hf9b7768_0.conda"
+checksum = "sha256:11a8f519c148e9ce968b78ee718965a1166af135321e1803941ee6f92bd5862c"
+
+[conda-packages.linux-arm64-musl."libprotobuf-6.33.5-h084db60_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libprotobuf-6.33.5-h084db60_2.conda"
+checksum = "sha256:9eb0976abcb468898c496d1eea2368e38d774bf637bf78c907636e82252d83bc"
+
+[conda-packages.linux-arm64-musl."librsvg-2.62.4-ha90e91f_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/librsvg-2.62.4-ha90e91f_0.conda"
+checksum = "sha256:4692f158b2a2e79f299904e0d3ce91a0b05a58c243748bef78d9d08bf4c38348"
+
+[conda-packages.linux-arm64-musl."libsndfile-1.2.2-h30591a0_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libsndfile-1.2.2-h30591a0_2.conda"
+checksum = "sha256:f0b6844c09cdec608ca504bd97c5d64a5596a25f66ad806381f9d63dfc89e432"
+
+[conda-packages.linux-arm64-musl."libstdcxx-16.2.0-hef695bb_7@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libstdcxx-16.2.0-hef695bb_7.conda"
+checksum = "sha256:b241a3acfa9cdb1359112864a1241225533c92642de3000d52ae65ef5d3a9786"
+
+[conda-packages.linux-arm64-musl."libstdcxx-ng-16.2.0-hdbbeba8_7@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libstdcxx-ng-16.2.0-hdbbeba8_7.conda"
+checksum = "sha256:cfe644e4cf78302e605f7dc1cfa23ee4edabf5b72f84c92436f5f51c3003542c"
+
+[conda-packages.linux-arm64-musl."libsystemd0-262.2-hd1ea486_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libsystemd0-262.2-hd1ea486_2.conda"
+checksum = "sha256:640ed30954b57d65bd53f759c9ea8109227bf60388746dcf023fd886fac04ce7"
+
+[conda-packages.linux-arm64-musl."libtiff-4.7.2-he0136db_4@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libtiff-4.7.2-he0136db_4.conda"
+checksum = "sha256:19ac87288c3f98efca1e0d2865440cbb9601bc7a2840d1adfeb355f9bcaabbe8"
+
+[conda-packages.linux-arm64-musl."libudev1-262.2-hd1ea486_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libudev1-262.2-hd1ea486_2.conda"
+checksum = "sha256:ed2b198d58b7012d8548aadae4b04724fedfa2c309e5936d450859ce23676452"
+
+[conda-packages.linux-arm64-musl."libunwind-1.8.3-hd468758_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libunwind-1.8.3-hd468758_1.conda"
+checksum = "sha256:37c3a2c7bb0d5c722de5bfbbc162fe28be1a37030f6200a0f601c5761d97ea28"
+
+[conda-packages.linux-arm64-musl."liburing-2.15-h45ce4d5_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/liburing-2.15-h45ce4d5_1.conda"
+checksum = "sha256:0e0cfceefe181d7e8bb4ce46aee333e239ea84f18ce0993e496a9c36f60000c8"
+
+[conda-packages.linux-arm64-musl."libusb-1.0.30-h25c9a66_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libusb-1.0.30-h25c9a66_1.conda"
+checksum = "sha256:4f676d96d38ff1be9c4e772ae78c74caf7aa260e1280d30533f931067031451f"
+
+[conda-packages.linux-arm64-musl."libuuid-2.42.4-hd6fdeab_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libuuid-2.42.4-hd6fdeab_1.conda"
+checksum = "sha256:66d4d6201d52b4e3679dcfcc73658902a1cfb1a096f9d72a7b2d93d78e13948a"
+
+[conda-packages.linux-arm64-musl."libvorbis-1.3.7-h7ac5ae9_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libvorbis-1.3.7-h7ac5ae9_2.conda"
+checksum = "sha256:066708ca7179a1c6e5639d015de7ed6e432b93ad50525843db67d57eb1ba1faf"
+
+[conda-packages.linux-arm64-musl."libvpx-1.15.2-h4154aff_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libvpx-1.15.2-h4154aff_1.conda"
+checksum = "sha256:ee8718715a6191cba72a4517db535c42c64de0ce66ff95700dc28dcf89f34866"
+
+[conda-packages.linux-arm64-musl."libvulkan-loader-1.4.363.0-h1a77ef7_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libvulkan-loader-1.4.363.0-h1a77ef7_0.conda"
+checksum = "sha256:0258993453280e6571d266185a82dcca9ec36025c4f4bbf9ee7809f91c159704"
+
+[conda-packages.linux-arm64-musl."libwebp-base-1.6.0-ha2e29f5_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libwebp-base-1.6.0-ha2e29f5_1.conda"
+checksum = "sha256:4c64e6843d64876d054a28ecbab70abdf145da3c2cbdaa4a43db26cdf0fd760b"
+
+[conda-packages.linux-arm64-musl."libxcb-1.17.0-h3f04742_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libxcb-1.17.0-h3f04742_3.conda"
+checksum = "sha256:946a799e25b9e43553ae827e6559b452b733c69f0478f9fd12bb4919b598e4b3"
+
+[conda-packages.linux-arm64-musl."libxkbcommon-1.13.2-hcfc8558_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libxkbcommon-1.13.2-hcfc8558_2.conda"
+checksum = "sha256:f3ba238e74d7da4638e6b5191f39fbe7e43ce0662a8144d1dc0999eab3286917"
+
+[conda-packages.linux-arm64-musl."libxml2-16-2.15.4-h1184b48_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libxml2-16-2.15.4-h1184b48_2.conda"
+checksum = "sha256:c6bb31369b235a3a5916cffb29ef2e1ced72be5429d4aa88a6bf51c9c4254459"
+
+[conda-packages.linux-arm64-musl."libxml2-2.15.4-h5963a33_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libxml2-2.15.4-h5963a33_2.conda"
+checksum = "sha256:373bf71fd12b519a8132b5337c828d57fbec6d76de45a07e265b56659b8ea08e"
+
+[conda-packages.linux-arm64-musl."libzlib-1.3.2-hef77f89_4@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/libzlib-1.3.2-hef77f89_4.conda"
+checksum = "sha256:faeb5886b73b781af423464b431bdcf30aa2c59cda04f9861a7c404b5d1769bf"
+
+[conda-packages.linux-arm64-musl."mpg123-1.32.9-h2b27223_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/mpg123-1.32.9-h2b27223_0.conda"
+checksum = "sha256:ba1db90daae7e13aa3974a298ad4f215acb1202505e0b945e76178cb5af6d76e"
+
+[conda-packages.linux-arm64-musl."openh264-2.6.0-h71d5e59_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/openh264-2.6.0-h71d5e59_2.conda"
+checksum = "sha256:36bb8c4b5533e73782c047f6f1d1bd6239e2613b6451fc6c3d7d7b9ddc27959b"
+
+[conda-packages.linux-arm64-musl."openssl-3.6.5-he6ad1d5_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/openssl-3.6.5-he6ad1d5_0.conda"
+checksum = "sha256:238136f1df197ecd89bafd728a34d0642176f3170423d13d8276746d675a9485"
+
+[conda-packages.linux-arm64-musl."pango-1.58.2-ha8baf52_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pango-1.58.2-ha8baf52_3.conda"
+checksum = "sha256:2c85bd0810c46656d518ec8359a1eca95505ea3c2048bbfdac17e2b9876ded16"
+
+[conda-packages.linux-arm64-musl."pcre2-10.49-he574923_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pcre2-10.49-he574923_0.conda"
+checksum = "sha256:2c01cc846cfd629ade4792e38e9880266077fc9ffc2c6724016008541893888d"
+
+[conda-packages.linux-arm64-musl."pixman-0.46.4-h7ac5ae9_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pixman-0.46.4-h7ac5ae9_3.conda"
+checksum = "sha256:ed718d35c744ceef33063b5686f27b4b8d30d4065485e24efafb248658ee83b5"
+
+[conda-packages.linux-arm64-musl."pthread-stubs-0.4-h5bc82ec_1004@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pthread-stubs-0.4-h5bc82ec_1004.conda"
+checksum = "sha256:c66ea2c8f64b815b24344340a8a9d62152359dbf48a6151b1f282fdf35204d83"
+
+[conda-packages.linux-arm64-musl."pugixml-1.15-h6ef32b0_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pugixml-1.15-h6ef32b0_0.conda"
+checksum = "sha256:adc17205a87e064508d809fe5542b7cf49f9b9a458418f8448e2fc895fcd04f3"
+
+[conda-packages.linux-arm64-musl."pulseaudio-client-17.0-hcdf0bd4_4@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/pulseaudio-client-17.0-hcdf0bd4_4.conda"
+checksum = "sha256:95492d8a94c8b976cda618b814008e0359f8477c8ba59e8ad7ff58f6a58aa91f"
+
+[conda-packages.linux-arm64-musl."sdl2-2.32.56-h4125222_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/sdl2-2.32.56-h4125222_1.conda"
+checksum = "sha256:c5eecba0aa168feba026961e530cfee24a7c535265564c02877722871e7b0360"
+
+[conda-packages.linux-arm64-musl."sdl3-3.4.22-h1a7223b_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/sdl3-3.4.22-h1a7223b_0.conda"
+checksum = "sha256:ca193e5f503d8e26ac575e1a7796d736a49dd0e2176bc387751a4d0fdf64366d"
+
+[conda-packages.linux-arm64-musl."shaderc-2025.5-hfeb5c2c_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/shaderc-2025.5-hfeb5c2c_1.conda"
+checksum = "sha256:bf3f47847832e33acbcb7a1aba948f3b574979ad2a91f2ebdc9fc685c09433db"
+
+[conda-packages.linux-arm64-musl."snappy-1.2.2-h7d29b6f_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/snappy-1.2.2-h7d29b6f_2.conda"
+checksum = "sha256:195f2b5df5607b117aab69817cc1610ac61be09b73f33af05bd44dc7711dbd53"
+
+[conda-packages.linux-arm64-musl."spirv-tools-2026.4-hde6636f_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/spirv-tools-2026.4-hde6636f_2.conda"
+checksum = "sha256:d058bbe500b0ef6c894762a459b51cf538d8012c1083b1fa373b3a9432f91f91"
+
+[conda-packages.linux-arm64-musl."svt-av1-4.0.1-hfae3067_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/svt-av1-4.0.1-hfae3067_0.conda"
+checksum = "sha256:6518e4575e83e38b07460f504b6467124f9a16e4d368af42ca54a69603002078"
+
+[conda-packages.linux-arm64-musl."tbb-2023.2.0-hdaecc9b_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/tbb-2023.2.0-hdaecc9b_0.conda"
+checksum = "sha256:d9f85e3a826b655c6188e5f30ef17c32835d702c9bfc5a69379ea748f23f65f0"
+
+[conda-packages.linux-arm64-musl."tcm-1.6.0-hdaecc9b_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/tcm-1.6.0-hdaecc9b_0.conda"
+checksum = "sha256:1a57144ce4daa5a606464c33d35a057a54d746525eeff16b4b575ae2bb556f62"
+
+[conda-packages.linux-arm64-musl."wayland-1.26.0-h637a836_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/wayland-1.26.0-h637a836_2.conda"
+checksum = "sha256:0692327145e39b3484382c2b069003b08398e961575bb6d35d3246f1cafa5d58"
+
+[conda-packages.linux-arm64-musl."x264-1!164.3095-pl5321hac29afa_3@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/x264-1!164.3095-pl5321hac29afa_3.conda"
+checksum = "sha256:1b72d27e582716b9649e98852418b008dd8349513ea0c32bb780391c83407fdf"
+
+[conda-packages.linux-arm64-musl."x265-3.5-hfb1330e_4@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/x265-3.5-hfb1330e_4.conda"
+checksum = "sha256:3ba4a9842bd1743fe9bb9db4cad22ef1740c9923f2b1d8b61e6fa70cf20368ce"
+
+[conda-packages.linux-arm64-musl."xkeyboard-config-2.48-h8c2e508_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xkeyboard-config-2.48-h8c2e508_1.conda"
+checksum = "sha256:cb63682d437b4999896a215c755518514a5cd581de097f012167ae47d63478b7"
+
+[conda-packages.linux-arm64-musl."xorg-libice-1.1.2-h80f16a2_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libice-1.1.2-h80f16a2_0.conda"
+checksum = "sha256:e56bb636aefe3503a53520a0b7f3737f3a26fe0accf0befffc24d1c0ddd27008"
+
+[conda-packages.linux-arm64-musl."xorg-libsm-1.2.6-hf23e593_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libsm-1.2.6-hf23e593_1.conda"
+checksum = "sha256:4978f89a764b54dc8be7a115b2d57f570f793243f3227653232742ce0946101b"
+
+[conda-packages.linux-arm64-musl."xorg-libx11-1.8.14-h3f04742_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libx11-1.8.14-h3f04742_0.conda"
+checksum = "sha256:233129520952cb5b5725aa5e0f76f5dfa3c16575131ecd0373fc20c11ddd4b5b"
+
+[conda-packages.linux-arm64-musl."xorg-libxau-1.0.12-h5bc82ec_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxau-1.0.12-h5bc82ec_2.conda"
+checksum = "sha256:6b22ffc0137003b41d44db995a3536737e2a2c854c8ed55c8a4eb6377d502abf"
+
+[conda-packages.linux-arm64-musl."xorg-libxcursor-1.2.3-h5bc82ec_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxcursor-1.2.3-h5bc82ec_1.conda"
+checksum = "sha256:848f626a423bba7700e1ceb4890ecc99a899a823e7144ee4fc352f5a7611a47f"
+
+[conda-packages.linux-arm64-musl."xorg-libxdmcp-1.1.5-h5bc82ec_2@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxdmcp-1.1.5-h5bc82ec_2.conda"
+checksum = "sha256:db2b37227a888d23269855409a9b2179e493c59f2ec9ee2071bf3fd198767ffd"
+
+[conda-packages.linux-arm64-musl."xorg-libxext-1.3.7-h5bc82ec_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxext-1.3.7-h5bc82ec_1.conda"
+checksum = "sha256:e2cc4ba2b5291710f9ae3e88d917d778ce7911262450e673ba8a597a5d43490a"
+
+[conda-packages.linux-arm64-musl."xorg-libxfixes-6.0.2-h5bc82ec_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxfixes-6.0.2-h5bc82ec_1.conda"
+checksum = "sha256:fc432dbef14598e2fd283760c2a14536472c2441986264308b4cc1877a263e00"
+
+[conda-packages.linux-arm64-musl."xorg-libxi-1.8.4-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxi-1.8.4-h5bc82ec_0.conda"
+checksum = "sha256:73ea27a634ab205a224500cd41a825584a6cf0df44bb91be74b5374463fa796e"
+
+[conda-packages.linux-arm64-musl."xorg-libxrandr-1.5.5-h5bc82ec_1@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxrandr-1.5.5-h5bc82ec_1.conda"
+checksum = "sha256:f2461efa138a03d25c4cff337e9db52c762ae93ab426f578234a2ea1cac50eb5"
+
+[conda-packages.linux-arm64-musl."xorg-libxrender-0.9.13-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxrender-0.9.13-h5bc82ec_0.conda"
+checksum = "sha256:fc8a9ff04d1f2a83cc230cacccd3253a09e76e10a351bc5d0d1c880dec6fe639"
+
+[conda-packages.linux-arm64-musl."xorg-libxscrnsaver-1.2.4-h86ecc28_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxscrnsaver-1.2.4-h86ecc28_0.conda"
+checksum = "sha256:ab88b1533e7498baeb00cbda50c899a6fe73eaee14df32c57b8ad3f2a0b3cc26"
+
+[conda-packages.linux-arm64-musl."xorg-libxtst-1.2.6-h5bc82ec_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/xorg-libxtst-1.2.6-h5bc82ec_0.conda"
+checksum = "sha256:fb783690e69a901f57cd564ad5de9b8f490c6dcf36620205ef9435a0da162b33"
+
+[conda-packages.linux-arm64-musl."zstd-1.6.0-hb4c5c4e_0@c0a10c7ebd82c33a94bf80669094e8e6"]
+url = "https://conda.anaconda.org/conda-forge/linux-aarch64/zstd-1.6.0-hb4c5c4e_0.conda"
+checksum = "sha256:83e2fd368c85e72a3adf112eb048c1fca00c50596149e2b614ab8fa12a043f4c"
+
+[conda-packages.linux-x64."_openmp_mutex-4.5-20_gnu@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/_openmp_mutex-4.5-20_gnu.conda"
+checksum = "sha256:1dd3fffd892081df9726d7eb7e0dea6198962ba775bd88842135a4ddb4deb3c9"
+
+[conda-packages.linux-x64."alsa-lib-1.2.16.1-h7cc23a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/alsa-lib-1.2.16.1-h7cc23a3_1.conda"
+checksum = "sha256:a35bddac04be093769e81814465a537961c6ed0f8d3cc23d6dce6ecdfaf71821"
+
+[conda-packages.linux-x64."aom-3.9.1-hac33072_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/aom-3.9.1-hac33072_0.conda"
+checksum = "sha256:b08ef033817b5f9f76ce62dfcac7694e7b6b4006420372de22494503decac855"
+
+[conda-packages.linux-x64."bzip2-1.0.8-hda65f42_10@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/bzip2-1.0.8-hda65f42_10.conda"
+checksum = "sha256:1a0d382c515ebf55f8ee1f38c8b81bc95af5c2acc42ad53b66bc5df932032f96"
+
+[conda-packages.linux-x64."ca-certificates-2026.11.20-hbd8a1cb_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/ca-certificates-2026.11.20-hbd8a1cb_0.conda"
+checksum = "sha256:8c104262bf331b14478e36c6cedd63b558d4b7ff96f218742a91878353edeed1"
+
+[conda-packages.linux-x64."cairo-1.18.6-h9f5ca07_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/cairo-1.18.6-h9f5ca07_2.conda"
+checksum = "sha256:168d9e5486a06b96eafe59cfedfd76f9631f2bbcab133eed6cca2431467208b6"
+
+[conda-packages.linux-x64."dav1d-1.2.1-hd590300_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/dav1d-1.2.1-hd590300_0.conda"
+checksum = "sha256:22053a5842ca8ee1cf8e1a817138cdb5e647eb2c46979f84153f6ad7bde73020"
+
+[conda-packages.linux-x64."dbus-1.16.2-he8c428d_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/dbus-1.16.2-he8c428d_2.conda"
+checksum = "sha256:87a0a42d4ccc527597eff3234509dfb03e0d9bf67d5e2b6fc758e2ef389d8abe"
+
+[conda-packages.linux-x64."font-ttf-dejavu-sans-mono-2.37-hab24e00_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-dejavu-sans-mono-2.37-hab24e00_0.tar.bz2"
+checksum = "sha256:58d7f40d2940dd0a8aa28651239adbf5613254df0f75789919c4e6762054403b"
+
+[conda-packages.linux-x64."font-ttf-inconsolata-3.000-h77eed37_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-inconsolata-3.000-h77eed37_0.tar.bz2"
+checksum = "sha256:c52a29fdac682c20d252facc50f01e7c2e7ceac52aa9817aaf0bb83f7559ec5c"
+
+[conda-packages.linux-x64."font-ttf-source-code-pro-2.038-h77eed37_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-source-code-pro-2.038-h77eed37_0.tar.bz2"
+checksum = "sha256:00925c8c055a2275614b4d983e1df637245e19058d79fc7dd1a93b8d9fb4b139"
+
+[conda-packages.linux-x64."font-ttf-ubuntu-0.83-h77eed37_4@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-ubuntu-0.83-h77eed37_4.conda"
+checksum = "sha256:a7384ac883b1acf492fd1aef27431f0f1a647bbb8b5709a1bfab11b0a765f5e5"
+
+[conda-packages.linux-x64."fontconfig-2.18.4-h4db4eae_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/fontconfig-2.18.4-h4db4eae_0.conda"
+checksum = "sha256:0bc4c652727b3f9002d6a04c58823a3afc48ecd8c09b1ce5b2760bb5978d192e"
+
+[conda-packages.linux-x64."fonts-conda-ecosystem-1-0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/fonts-conda-ecosystem-1-0.tar.bz2"
+checksum = "sha256:a997f2f1921bb9c9d76e6fa2f6b408b7fa549edd349a77639c9fe7a23ea93e61"
+
+[conda-packages.linux-x64."fonts-conda-forge-1-hc364b38_1@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/fonts-conda-forge-1-hc364b38_1.conda"
+checksum = "sha256:54eea8469786bc2291cc40bca5f46438d3e062a399e8f53f013b6a9f50e98333"
+
+[conda-packages.linux-x64."freetype-2.15.0-ha770c72_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/freetype-2.15.0-ha770c72_0.conda"
+checksum = "sha256:bd4790c10285fcef01639075cce78e601dd815e26ecb87ea01f6e6f3f51da800"
+
+[conda-packages.linux-x64."fribidi-1.0.18-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/fribidi-1.0.18-h7cc23a3_0.conda"
+checksum = "sha256:6cabdf62dad4973ef0fe8b0d80c4b5b5d76ac9249da91f26f663cb44acdcc6a1"
+
+[conda-packages.linux-x64."gdk-pixbuf-2.44.8-he37c42e_4@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/gdk-pixbuf-2.44.8-he37c42e_4.conda"
+checksum = "sha256:aab954771c322e156de5dde28a253df590f80fdc4dab699358a3d07a565b5e1c"
+
+[conda-packages.linux-x64."glslang-16.7.0-h980caa0_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/glslang-16.7.0-h980caa0_0.conda"
+checksum = "sha256:679bb66ae89926bf34f50e17293e96cfef3e12626cf45a9a4833af2f6461d534"
+
+[conda-packages.linux-x64."gmp-6.3.0-hfd2156b_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/gmp-6.3.0-hfd2156b_3.conda"
+checksum = "sha256:f36c336efc874f346a53a9011f67e997f9faac505562cc18c13b6d399cfe61c7"
+
+[conda-packages.linux-x64."graphite2-1.3.15-h54a6638_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/graphite2-1.3.15-h54a6638_1.conda"
+checksum = "sha256:7fa3b6a9c081fa3e545573152a788d061a0a0ba57df7251cc0f4f75225fc93e7"
+
+[conda-packages.linux-x64."harfbuzz-15.2.0-ha770c72_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/harfbuzz-15.2.0-ha770c72_0.conda"
+checksum = "sha256:3625d87cdd8426e32c2d320774e97ce0e7619e35168f5bf0ad5b6a274cfd2800"
+
+[conda-packages.linux-x64."icu-79.1-py314hb486520_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/icu-79.1-py314hb486520_0.conda"
+checksum = "sha256:9a339bedff62e63bb949383edc656956abef1f23663c879f7fcb66a004a18ef9"
+
+[conda-packages.linux-x64."intel-gmmlib-22.10.2-h7148c6a_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/intel-gmmlib-22.10.2-h7148c6a_0.conda"
+checksum = "sha256:a916de0f52de5ce16dc7869ca433dc420be55cae6a04592333ae9923545aa096"
+
+[conda-packages.linux-x64."intel-media-driver-26.1.6-hecca717_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/intel-media-driver-26.1.6-hecca717_0.conda"
+checksum = "sha256:7cbd7fda22db70c64af64c9173434a4ede58e4f220bda52a044e469aa94c65cb"
+
+[conda-packages.linux-x64."lame-3.100-h166bdaf_1003@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/lame-3.100-h166bdaf_1003.tar.bz2"
+checksum = "sha256:aad2a703b9d7b038c0f745b853c6bb5f122988fe1a7a096e0e606d9cbec4eaab"
+
+[conda-packages.linux-x64."lcms2-2.20-h9073bf1_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/lcms2-2.20-h9073bf1_0.conda"
+checksum = "sha256:f19bd0697093c5ba8b459f02dd3d21c5d953dc49db185fdf7a159153f7e3b7fd"
+
+[conda-packages.linux-x64."lerc-4.3.0-he78707d_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/lerc-4.3.0-he78707d_0.conda"
+checksum = "sha256:467aa52e9ba7a438f17944909e1904399eab863778ab501cf271e30cfa4bc6f3"
+
+[conda-packages.linux-x64."level-zero-1.36.0-h7148c6a_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/level-zero-1.36.0-h7148c6a_0.conda"
+checksum = "sha256:054b8626a9e41edf61e228a37fcb3ff0f6e7a498da52d6e8a6709cec2c0d1e01"
+
+[conda-packages.linux-x64."libabseil-20260107.1-cxx17_h7b12aa8_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libabseil-20260107.1-cxx17_h7b12aa8_0.conda"
+checksum = "sha256:a7a4481a4d217a3eadea0ec489826a69070fcc3153f00443aa491ed21527d239"
+
+[conda-packages.linux-x64."libass-0.17.4-h96ad9f0_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libass-0.17.4-h96ad9f0_0.conda"
+checksum = "sha256:035eb8b54e03e72e42ef707420f9979c7427776ea99e0f1e3c969f92eb573f19"
+
+[conda-packages.linux-x64."libbrotlicommon-1.2.1-h39a168f_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libbrotlicommon-1.2.1-h39a168f_1.conda"
+checksum = "sha256:c8e66e6987a9c604e4677cb044331039296b4824b0bab566d3ad0b6932eb613e"
+
+[conda-packages.linux-x64."libbrotlidec-1.2.1-ha411449_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libbrotlidec-1.2.1-ha411449_1.conda"
+checksum = "sha256:1c405e036e77b5ebdb5aec61cc3b36741fee0c96fe4d12509df255302d3d5c68"
+
+[conda-packages.linux-x64."libbrotlienc-1.2.1-h018ffa1_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libbrotlienc-1.2.1-h018ffa1_1.conda"
+checksum = "sha256:f4546e1adc9edd339edf19c602ea6e1fdad7b6e9317e891c3db69fdbdbf2c7d0"
+
+[conda-packages.linux-x64."libcap-2.78-h084b8d7_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libcap-2.78-h084b8d7_1.conda"
+checksum = "sha256:8cb25174d6b6fac95d31e86cfe41faffc8ee9dacbf2bfd22e6c23377e8f338c1"
+
+[conda-packages.linux-x64."libdeflate-1.27-h3e2fecd_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libdeflate-1.27-h3e2fecd_0.conda"
+checksum = "sha256:2763640874e9a6b17ab691c079aef9a1e2ad12a22b3239b8e9c16f84675d5575"
+
+[conda-packages.linux-x64."libdovi-3.4.0-h39d0f39_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libdovi-3.4.0-h39d0f39_1.conda"
+checksum = "sha256:2b662358b456aab29e0c4b0e2b476d559fbc4639665cd32ebea66cc3f796fbd2"
+
+[conda-packages.linux-x64."libdrm-2.4.134-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libdrm-2.4.134-h7cc23a3_0.conda"
+checksum = "sha256:670145ee5beb3babe4cf9870bd41a228542cc8df78a08c3c08f29cae8b6e57df"
+
+[conda-packages.linux-x64."libegl-1.7.0-ha4b6fd6_5@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libegl-1.7.0-ha4b6fd6_5.conda"
+checksum = "sha256:13d3fde9c1dcf254968cc70652222a43f25d04e69555ccf855553110e753288e"
+
+[conda-packages.linux-x64."libexpat-2.11.0-hd2095e1_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libexpat-2.11.0-hd2095e1_0.conda"
+checksum = "sha256:f81a13d80aa62aa6cba1ab54cce5262eea4f2a05979a0c35d0fe979f0ea94600"
+
+[conda-packages.linux-x64."libffi-3.7.0-h81df57d_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libffi-3.7.0-h81df57d_1.conda"
+checksum = "sha256:c8c7583ef063bc3c430f1d48298e5ad24f796a35c22ed5b14183325825a61106"
+
+[conda-packages.linux-x64."libflac-1.5.0-he200343_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libflac-1.5.0-he200343_1.conda"
+checksum = "sha256:e755e234236bdda3d265ae82e5b0581d259a9279e3e5b31d745dc43251ad64fb"
+
+[conda-packages.linux-x64."libfreetype-2.15.0-ha770c72_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libfreetype-2.15.0-ha770c72_0.conda"
+checksum = "sha256:e57e404fda60d34374eb7c7bce217af9d42c54c4cccfc7b37efceffa15bb8794"
+
+[conda-packages.linux-x64."libfreetype6-2.15.0-h5e6c136_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libfreetype6-2.15.0-h5e6c136_0.conda"
+checksum = "sha256:62c78e23a7493fb6552906b6fed459817a1185f54e98b461db061f1cfef918a5"
+
+[conda-packages.linux-x64."libgcc-16.2.0-ha9f2e26_7@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libgcc-16.2.0-ha9f2e26_7.conda"
+checksum = "sha256:e031634c3a928f9594eba868bc46ef5230d6571a364a0c63215b06c4563bfcea"
+
+[conda-packages.linux-x64."libgcc-ng-16.2.0-h69a702a_7@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libgcc-ng-16.2.0-h69a702a_7.conda"
+checksum = "sha256:03b54d7008de080a17cc2174b0e4acd6d06e1c981b2eb19846f46d8f59966034"
+
+[conda-packages.linux-x64."libgl-1.7.0-ha4b6fd6_5@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libgl-1.7.0-ha4b6fd6_5.conda"
+checksum = "sha256:7b2e7e31e8a4f5a01c45ecadcd8aa68c8f733b035240bc7ba9881835ef4bf7b4"
+
+[conda-packages.linux-x64."libglib-2.90.2-hb382ddc_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libglib-2.90.2-hb382ddc_0.conda"
+checksum = "sha256:49b89a4bfc35cc2bdf2cdc227e1a7e5caf77be7da444b52459511174d0e2dc96"
+
+[conda-packages.linux-x64."libglvnd-1.7.0-ha4b6fd6_5@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libglvnd-1.7.0-ha4b6fd6_5.conda"
+checksum = "sha256:6eb77601a44b78c4631d886d54ef54f321c2bdc69fdefc4065a1e0491f030c76"
+
+[conda-packages.linux-x64."libglx-1.7.0-ha4b6fd6_5@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libglx-1.7.0-ha4b6fd6_5.conda"
+checksum = "sha256:d1f0d51aea6bcc5d915969cbed32e72a8ed6a95931b87357ef8d0866573688c4"
+
+[conda-packages.linux-x64."libgomp-16.2.0-he0feb66_7@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libgomp-16.2.0-he0feb66_7.conda"
+checksum = "sha256:92a0bb350c7be6a4eedcb4e111c60aefd176018e6b1c009a6e025dbe9bbcd758"
+
+[conda-packages.linux-x64."libharfbuzz-15.2.0-h3ca84f1_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libharfbuzz-15.2.0-h3ca84f1_0.conda"
+checksum = "sha256:f8a12d4735e63866f5e6c3a5bbd35623b0fe34fafb45c7e15ce0a60353dbc13b"
+
+[conda-packages.linux-x64."libharfbuzz-devel-15.2.0-h3ca84f1_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libharfbuzz-devel-15.2.0-h3ca84f1_0.conda"
+checksum = "sha256:d0b233acc84dfeebb9cb013978d393267f8f80de022a0a76a558f0c06b8137eb"
+
+[conda-packages.linux-x64."libhwloc-2.15.0-default_hd7c4d0c_1001@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libhwloc-2.15.0-default_hd7c4d0c_1001.conda"
+checksum = "sha256:a140f8b94caad6ea27e9deba66a74ae2566976591db8a867677c652add6ee5a0"
+
+[conda-packages.linux-x64."libhwy-1.4.0-h57c4cff_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libhwy-1.4.0-h57c4cff_2.conda"
+checksum = "sha256:06ab9eb5db305b29f0f671dced4a43eca4b0c1990351bad963d25341057f74d4"
+
+[conda-packages.linux-x64."libiconv-1.18-h0cb94f2_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libiconv-1.18-h0cb94f2_3.conda"
+checksum = "sha256:f943117edb9cd4d9c61cc972eee5a34291dc55ea7a6e9e38da104995841cbcb6"
+
+[conda-packages.linux-x64."libjpeg-turbo-3.2.1-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libjpeg-turbo-3.2.1-h7cc23a3_0.conda"
+checksum = "sha256:2f7d092a3212884825c43814575225fde8a9190611bc0e38c55e0dae45e329ac"
+
+[conda-packages.linux-x64."libjxl-0.11.2-h174a0a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libjxl-0.11.2-h174a0a3_1.conda"
+checksum = "sha256:0c8a78c6a42a6e4c6de3a5e82d692f60400d43f4cc80591745f28b37daad9c70"
+
+[conda-packages.linux-x64."liblzma-5.8.5-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/liblzma-5.8.5-h7cc23a3_0.conda"
+checksum = "sha256:1c8eed71afb44eb91bb021853327bf9ae32d42087cb099a2af129000b1cebabb"
+
+[conda-packages.linux-x64."libogg-1.3.5-hebe6cf0_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libogg-1.3.5-hebe6cf0_2.conda"
+checksum = "sha256:d4c3343cc58f55a7f919e874ef3a3227db5adc77b79d281e22bb37db47d6c6b6"
+
+[conda-packages.linux-x64."libopenvino-2026.0.0-hb56ce9e_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-2026.0.0-hb56ce9e_1.conda"
+checksum = "sha256:a396a2d1aa267f21c98717ac097138b32e41e4c40ae501729bded3801476eeb5"
+
+[conda-packages.linux-x64."libopenvino-auto-batch-plugin-2026.0.0-hd85de46_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-auto-batch-plugin-2026.0.0-hd85de46_1.conda"
+checksum = "sha256:286de85805dc69ce0bd25367ae2a20c8096ddef35eb2483474eb246dacd5387e"
+
+[conda-packages.linux-x64."libopenvino-auto-plugin-2026.0.0-hd85de46_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-auto-plugin-2026.0.0-hd85de46_1.conda"
+checksum = "sha256:9988ed6339a5eb044ae8d079e2b22f5a310c41e49a0cf716057f30b21ef9cec2"
+
+[conda-packages.linux-x64."libopenvino-hetero-plugin-2026.0.0-hd41364c_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-hetero-plugin-2026.0.0-hd41364c_1.conda"
+checksum = "sha256:c7db498aeda5b0f36b347f4211b93b66ba108faaf54157a08bae8fa3c3af5f81"
+
+[conda-packages.linux-x64."libopenvino-intel-cpu-plugin-2026.0.0-hb56ce9e_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-intel-cpu-plugin-2026.0.0-hb56ce9e_1.conda"
+checksum = "sha256:01a28c0bd1f205b3800e7759e30bc8e8a75836e0d5a73a745b4da42837bbb174"
+
+[conda-packages.linux-x64."libopenvino-intel-gpu-plugin-2026.0.0-hb56ce9e_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-intel-gpu-plugin-2026.0.0-hb56ce9e_1.conda"
+checksum = "sha256:720b87e1d5f1a10c577e040d4bf425072a978e925c6dfab8b1551bc848007c94"
+
+[conda-packages.linux-x64."libopenvino-intel-npu-plugin-2026.0.0-hb56ce9e_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-intel-npu-plugin-2026.0.0-hb56ce9e_1.conda"
+checksum = "sha256:df7eb2b23a1af38f2cd2281353309f2e2a04da1374ecedc7c6745c2a67ba617c"
+
+[conda-packages.linux-x64."libopenvino-ir-frontend-2026.0.0-hd41364c_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-ir-frontend-2026.0.0-hd41364c_1.conda"
+checksum = "sha256:8e7356b0b80b3f180615e264694d6811d388b210155d419553ff64e42f78ffa0"
+
+[conda-packages.linux-x64."libopenvino-onnx-frontend-2026.0.0-h7a07914_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-onnx-frontend-2026.0.0-h7a07914_1.conda"
+checksum = "sha256:35a68214201e807bd9a31f94e618cb6a5385198e89eef46dde6c122cff77da58"
+
+[conda-packages.linux-x64."libopenvino-paddle-frontend-2026.0.0-h7a07914_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-paddle-frontend-2026.0.0-h7a07914_1.conda"
+checksum = "sha256:cb37b717480207a66443a93d4342cf88210a74c0820fc0edd70e4fc791a64779"
+
+[conda-packages.linux-x64."libopenvino-pytorch-frontend-2026.0.0-hecca717_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-pytorch-frontend-2026.0.0-hecca717_1.conda"
+checksum = "sha256:086469e5cd8bfde48975fe8641a7d6924e3da00d75dd06c99e03a78df03a0568"
+
+[conda-packages.linux-x64."libopenvino-tensorflow-frontend-2026.0.0-h78e8023_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-tensorflow-frontend-2026.0.0-h78e8023_1.conda"
+checksum = "sha256:3a9a404bc9fd39e7395d49f4bd8facb58a01a31aeceabe8723a9d4f8eb5cc381"
+
+[conda-packages.linux-x64."libopenvino-tensorflow-lite-frontend-2026.0.0-hecca717_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-tensorflow-lite-frontend-2026.0.0-hecca717_1.conda"
+checksum = "sha256:e7cee37c92ed0b62c0458c13937b6ad66319f1879f236a31c3a67391a999f429"
+
+[conda-packages.linux-x64."libopus-1.6.1-hebe6cf0_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopus-1.6.1-hebe6cf0_1.conda"
+checksum = "sha256:82873b6c8478e19ab7aef0828ad3619b6633ad185a90a52f39dcb2c30c0c075e"
+
+[conda-packages.linux-x64."libpango-1.58.2-hce4e988_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libpango-1.58.2-hce4e988_3.conda"
+checksum = "sha256:251dfa10f843dfb14ccc8c33d7ec0f18ac75f51be119100f65468a046b1b33ce"
+
+[conda-packages.linux-x64."libpango-devel-1.58.2-h317d9d0_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libpango-devel-1.58.2-h317d9d0_3.conda"
+checksum = "sha256:75df9cf6e8c8b94648beaa8c7bf0d3c1efd7c3e0ebfb26529e415185a065c2a3"
+
+[conda-packages.linux-x64."libpciaccess-0.19-hb03c661_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libpciaccess-0.19-hb03c661_1.conda"
+checksum = "sha256:addc80c69d362a9e6c40305c493139a8e9ee504b2f45a6687dbdaa9da3c6183c"
+
+[conda-packages.linux-x64."libplacebo-7.351.0-h9eeb4b2_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libplacebo-7.351.0-h9eeb4b2_2.conda"
+checksum = "sha256:e27f76ffb722e3594560febde4b984a2194b8b08266274cee0ced4bcb760072d"
+
+[conda-packages.linux-x64."libpng-1.6.59-h922cc85_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libpng-1.6.59-h922cc85_0.conda"
+checksum = "sha256:c7381be8ef713501f6cd2f5ad473e401f2edeaec3c46788296b8dbf0de165e15"
+
+[conda-packages.linux-x64."libprotobuf-6.33.5-h538a264_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libprotobuf-6.33.5-h538a264_2.conda"
+checksum = "sha256:eb296398f05e3c1d0df2b616e7dd58b1d764540b5241ecf796480cdf82b29d2a"
+
+[conda-packages.linux-x64."librsvg-2.62.4-ha427ee3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/librsvg-2.62.4-ha427ee3_0.conda"
+checksum = "sha256:b8036adad17ceddcef416790131492fd236d34c64a0b2754934903087fa84279"
+
+[conda-packages.linux-x64."libsndfile-1.2.2-hc7d488a_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libsndfile-1.2.2-hc7d488a_2.conda"
+checksum = "sha256:57cb5f92110324c04498b96563211a1bca6a74b2918b1e8df578bfed03cc32e4"
+
+[conda-packages.linux-x64."libstdcxx-16.2.0-h934c35e_7@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libstdcxx-16.2.0-h934c35e_7.conda"
+checksum = "sha256:fa7018298629fc429971fffd6ecba3d27a7b02e4e890d6a93ea01ffebe8cb745"
+
+[conda-packages.linux-x64."libstdcxx-ng-16.2.0-hdf11a46_7@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libstdcxx-ng-16.2.0-hdf11a46_7.conda"
+checksum = "sha256:337f481db36cc357884f05f404ccd1b3a7e0fc1ee48ec5c884e4281d213bc863"
+
+[conda-packages.linux-x64."libsystemd0-262.2-h26e0ef7_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libsystemd0-262.2-h26e0ef7_2.conda"
+checksum = "sha256:224e65feded17aeedbb354c089b838151c6c77c5a6dfc539853d92fa9cdff8a1"
+
+[conda-packages.linux-x64."libtiff-4.7.2-h57b6509_4@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libtiff-4.7.2-h57b6509_4.conda"
+checksum = "sha256:8f75380893a07377126dd6577e9623036971b5876200a8e7ffb431cbb3966667"
+
+[conda-packages.linux-x64."libudev1-262.2-h26e0ef7_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libudev1-262.2-h26e0ef7_2.conda"
+checksum = "sha256:51c67099da7e0845b30b172c786f1f0ed8694f2998c3a0e06aaced3d4947aea7"
+
+[conda-packages.linux-x64."libunwind-1.8.3-hd2e8b67_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libunwind-1.8.3-hd2e8b67_1.conda"
+checksum = "sha256:298ad2cd734582f2f21b4026fe8d1856b3b2e8d2a673a21a31b965adf3b54750"
+
+[conda-packages.linux-x64."liburing-2.15-h4dbf13b_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/liburing-2.15-h4dbf13b_1.conda"
+checksum = "sha256:0f7961657a5bb65704d5de163c6a4405b6d5a922f8b94443fceec9682f744be0"
+
+[conda-packages.linux-x64."libusb-1.0.30-h0d1bbbc_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libusb-1.0.30-h0d1bbbc_1.conda"
+checksum = "sha256:e4a2807bf3306672f2f91f481e347d8d5d24e786130123cffe36a3d0d282d87e"
+
+[conda-packages.linux-x64."libuuid-2.42.4-hcfc3c73_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libuuid-2.42.4-hcfc3c73_1.conda"
+checksum = "sha256:0e2e8f2daa9306e67f046e31092d637431d8cf0a26c407ab22401d108c2d4631"
+
+[conda-packages.linux-x64."libva-2.24.1-hb83e432_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libva-2.24.1-hb83e432_1.conda"
+checksum = "sha256:ce7fbe2855257467196613b9fa2bdedb36d4fc3419c43804e52cfe9eb094a35e"
+
+[conda-packages.linux-x64."libvorbis-1.3.7-h54a6638_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libvorbis-1.3.7-h54a6638_2.conda"
+checksum = "sha256:ca494c99c7e5ecc1b4cd2f72b5584cef3d4ce631d23511184411abcbb90a21a5"
+
+[conda-packages.linux-x64."libvpl-2.16.0-h54a6638_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libvpl-2.16.0-h54a6638_0.conda"
+checksum = "sha256:38850657dd6835613ef16b34895a54bea98bc7639db6a649c886b331635714fc"
+
+[conda-packages.linux-x64."libvpx-1.15.2-hd2095e1_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libvpx-1.15.2-hd2095e1_1.conda"
+checksum = "sha256:fa57017db022e72a4bf7f0136998340fff87a1f1304b4f6c91d9947ff2fdc9e4"
+
+[conda-packages.linux-x64."libvulkan-loader-1.4.363.0-h0e34353_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libvulkan-loader-1.4.363.0-h0e34353_0.conda"
+checksum = "sha256:3d15bb590ffb7ee6fdf9cd68333879312c53fbbd0e0780406aee2c0cea4e6fa2"
+
+[conda-packages.linux-x64."libwebp-base-1.6.0-hd42ef1d_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libwebp-base-1.6.0-hd42ef1d_1.conda"
+checksum = "sha256:8415001414f488c85b72b9d8cc2071dfb3981a47bc3c8eb56ef91a57d12eae7f"
+
+[conda-packages.linux-x64."libxcb-1.17.0-hb83e432_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libxcb-1.17.0-hb83e432_3.conda"
+checksum = "sha256:38021f35547021762c04860d1c9f2d3186b83e090e5f1773216045de06cf10cc"
+
+[conda-packages.linux-x64."libxkbcommon-1.13.2-h59c2f34_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libxkbcommon-1.13.2-h59c2f34_2.conda"
+checksum = "sha256:156fdf41b9f3efc54c077b5b8570b810a87800b978c12348c27ec6e0ddc20359"
+
+[conda-packages.linux-x64."libxml2-16-2.15.4-h8e18bcb_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libxml2-16-2.15.4-h8e18bcb_2.conda"
+checksum = "sha256:3b856d9f0aebb61e94c5ad92796f176438f62e14054f2ce98674fabbab37adb3"
+
+[conda-packages.linux-x64."libxml2-2.15.4-he62e462_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libxml2-2.15.4-he62e462_2.conda"
+checksum = "sha256:e1984aba9fc49279cc458bb9871f89f2a8dec244bcb2db3e33a71bf079907ec4"
+
+[conda-packages.linux-x64."libzlib-1.3.2-hc0fcb76_4@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libzlib-1.3.2-hc0fcb76_4.conda"
+checksum = "sha256:0b0ff174da9faea7d76cbb844cc6bc566a1bb2ab7a03d1d4d2959ea984d247c3"
+
+[conda-packages.linux-x64."mpg123-1.32.9-h8142553_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/mpg123-1.32.9-h8142553_0.conda"
+checksum = "sha256:72393d525761389d0225534d20f4cd917e255704f337f84939b74464d9bc6acb"
+
+[conda-packages.linux-x64."ocl-icd-2.3.4-hb03c661_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/ocl-icd-2.3.4-hb03c661_1.conda"
+checksum = "sha256:75f3bf733523a338f73d6c276c4a26634877cd970edb558f2769d9fa52b100a9"
+
+[conda-packages.linux-x64."opencl-headers-2025.06.13-hecca717_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/opencl-headers-2025.06.13-hecca717_0.conda"
+checksum = "sha256:8de2f0cd8a659b01abf86e7fbb8cea4f28ada62fd288429a2bbc040db1b98dd0"
+
+[conda-packages.linux-x64."openh264-2.6.0-h8c49934_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/openh264-2.6.0-h8c49934_2.conda"
+checksum = "sha256:6d54eeb307488f725a8f14af955467249735fa69ffd822763e53784aff05b8a3"
+
+[conda-packages.linux-x64."openssl-3.6.5-h781a0a9_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/openssl-3.6.5-h781a0a9_0.conda"
+checksum = "sha256:9c1533f1cf784f0e250919c0c9762d0b0e6bc727a79290ffb7cea1ceca1d038c"
+
+[conda-packages.linux-x64."pango-1.58.2-h2f58602_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pango-1.58.2-h2f58602_3.conda"
+checksum = "sha256:255c7311441dddee7858279b799156387a6719d3a114dce861cbf379f6fb9d6e"
+
+[conda-packages.linux-x64."pcre2-10.49-h8b3dc9c_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pcre2-10.49-h8b3dc9c_0.conda"
+checksum = "sha256:63784a2dd0231cf8944b31a781b4ebab48954a94cd455d13585874370e46b658"
+
+[conda-packages.linux-x64."pixman-0.46.4-h54a6638_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pixman-0.46.4-h54a6638_3.conda"
+checksum = "sha256:829d8288764282de5a9f7b9169acb75cc7dc0b6c3fe2535cfe87dea3436bbc5d"
+
+[conda-packages.linux-x64."pthread-stubs-0.4-h7cc23a3_1004@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pthread-stubs-0.4-h7cc23a3_1004.conda"
+checksum = "sha256:4a44fd00ea73b79ca2c89b0727b9ccf61c506ead71e67a9abfa4c590042b5a4a"
+
+[conda-packages.linux-x64."pugixml-1.15-h3f63f65_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pugixml-1.15-h3f63f65_0.conda"
+checksum = "sha256:23c98a5000356e173568dc5c5770b53393879f946f3ace716bbdefac2a8b23d2"
+
+[conda-packages.linux-x64."pulseaudio-client-17.0-hb10c1b2_4@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pulseaudio-client-17.0-hb10c1b2_4.conda"
+checksum = "sha256:a044cfac9027a058bd6e59b6a514a6f08d735c85156bd30d577a5fd07f87581f"
+
+[conda-packages.linux-x64."sdl2-2.32.56-hee9eb32_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/sdl2-2.32.56-hee9eb32_1.conda"
+checksum = "sha256:2d4486899f0f099a4ed061d1502895fe65006812e64b896a95a425bad7d83088"
+
+[conda-packages.linux-x64."sdl3-3.4.22-h8e1bbd5_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/sdl3-3.4.22-h8e1bbd5_0.conda"
+checksum = "sha256:5470e866348ed792dd2e1e4b7f3c3c938005c67fbf423a6af54c34c53c5b62f7"
+
+[conda-packages.linux-x64."shaderc-2025.5-h718be3e_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/shaderc-2025.5-h718be3e_1.conda"
+checksum = "sha256:0c2d6f24ee2b614ee1da4d7d99cc9944ea1ace65455a47d48d8c1f726317168a"
+
+[conda-packages.linux-x64."snappy-1.2.2-h34e00bb_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/snappy-1.2.2-h34e00bb_2.conda"
+checksum = "sha256:8635d10c7f127808b09c0c8e77b21a255829e0934e49326548c949f7e0551f09"
+
+[conda-packages.linux-x64."spirv-tools-2026.4-h7148c6a_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/spirv-tools-2026.4-h7148c6a_2.conda"
+checksum = "sha256:e8791349946b2c98ffa5cc67cf1525931e066aef8a01800d6f7c151444a3f052"
+
+[conda-packages.linux-x64."svt-av1-4.0.1-hecca717_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/svt-av1-4.0.1-hecca717_0.conda"
+checksum = "sha256:4a1d2005153b9454fc21c9bad1b539df189905be49e851ec62a6212c2e045381"
+
+[conda-packages.linux-x64."tbb-2023.2.0-haa8c3ee_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/tbb-2023.2.0-haa8c3ee_0.conda"
+checksum = "sha256:5f95cb083354fbd84da9a6e80413bd00a36981487c70a0adefd64bc583f327ce"
+
+[conda-packages.linux-x64."tcm-1.6.0-haa8c3ee_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/tcm-1.6.0-haa8c3ee_0.conda"
+checksum = "sha256:3ee5f1a172a0d4d97674de8ea07e75c1916d9ed7514bbc24142c9b88adc396fe"
+
+[conda-packages.linux-x64."wayland-1.26.0-hc1c935e_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/wayland-1.26.0-hc1c935e_2.conda"
+checksum = "sha256:df65b987979e6d7f88e756494da5a230d4f2d08d17437d04eecd35559c3a04e4"
+
+[conda-packages.linux-x64."wayland-protocols-1.50-hd8ed1ab_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/wayland-protocols-1.50-hd8ed1ab_0.conda"
+checksum = "sha256:9061869103bf527526ccecfb217f0b9b553104fd6aee0fb91cafcd6ef6a5ff8f"
+
+[conda-packages.linux-x64."x264-1!164.3095-pl5321h63c0a64_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/x264-1!164.3095-pl5321h63c0a64_3.conda"
+checksum = "sha256:4a9f0f54bc10d3bf2e0bde433672942be0bc7f561457b7902a44fbb8d51d3efb"
+
+[conda-packages.linux-x64."x265-3.5-h73f68a7_4@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/x265-3.5-h73f68a7_4.conda"
+checksum = "sha256:fbf129786d8ed8949bddad9959c5edae25dc968efbe43a6567625f66d4bcf3b2"
+
+[conda-packages.linux-x64."xkeyboard-config-2.48-hebe6cf0_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xkeyboard-config-2.48-hebe6cf0_1.conda"
+checksum = "sha256:5d803109509756b39e018b780746ed4210cff640eb428fd58fa6c64c9c15ae6b"
+
+[conda-packages.linux-x64."xorg-libice-1.1.2-h280c20c_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libice-1.1.2-h280c20c_0.conda"
+checksum = "sha256:49b532d1df875c6749d9078b56a76f3f5db49a5abe0ca620b593ed474ef0ebf1"
+
+[conda-packages.linux-x64."xorg-libsm-1.2.6-h0d788c3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libsm-1.2.6-h0d788c3_1.conda"
+checksum = "sha256:ef907caee0665cf3b0f775602cc50e388e3bade8ce22ecade0873ff26604b2fd"
+
+[conda-packages.linux-x64."xorg-libx11-1.8.14-hb83e432_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libx11-1.8.14-hb83e432_0.conda"
+checksum = "sha256:1815dc9900bf3a4678caeb343bccbbc74cd5e5a5ff3f6e0a2c01c5e19cd9d30b"
+
+[conda-packages.linux-x64."xorg-libxau-1.0.12-h7cc23a3_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxau-1.0.12-h7cc23a3_2.conda"
+checksum = "sha256:3ec065b94554dc48a4ca582a960a5484bc166b26e83ce0954653e08d17e8bd53"
+
+[conda-packages.linux-x64."xorg-libxcursor-1.2.3-h7cc23a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxcursor-1.2.3-h7cc23a3_1.conda"
+checksum = "sha256:5a819cd8d06656559349175be63bab398947e9755fe54692fab1bfab5385211a"
+
+[conda-packages.linux-x64."xorg-libxdmcp-1.1.5-h7cc23a3_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxdmcp-1.1.5-h7cc23a3_2.conda"
+checksum = "sha256:8a095df9bc1d2e50f2504ce8858a047ae29ea634aad6cc0b43298c63361da6d9"
+
+[conda-packages.linux-x64."xorg-libxext-1.3.7-h7cc23a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxext-1.3.7-h7cc23a3_1.conda"
+checksum = "sha256:aa9bbe8b278aacc194e280ff5037f9f9a1f2c5b33ed97de8e7f01cfbe90dda43"
+
+[conda-packages.linux-x64."xorg-libxfixes-6.0.2-h7cc23a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxfixes-6.0.2-h7cc23a3_1.conda"
+checksum = "sha256:aec84f554fc897bf4085c7bc8b8f0740e4c224e13bca3cc51c93e7699d56f83a"
+
+[conda-packages.linux-x64."xorg-libxi-1.8.4-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxi-1.8.4-h7cc23a3_0.conda"
+checksum = "sha256:bb12543188be23b6e16e478d8b550d4e60bb52dc9c6f0667a5c865ceb3e7a881"
+
+[conda-packages.linux-x64."xorg-libxrandr-1.5.5-h7cc23a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxrandr-1.5.5-h7cc23a3_1.conda"
+checksum = "sha256:05a7f25d7f7f5cd32b27a019233ece97167fd8ade255bc13a0e49e53387f4c30"
+
+[conda-packages.linux-x64."xorg-libxrender-0.9.13-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxrender-0.9.13-h7cc23a3_0.conda"
+checksum = "sha256:008d610d6ec1d021ad678024afd5dcf534ff84d9c1e9d2877ff36d112c89896f"
+
+[conda-packages.linux-x64."xorg-libxscrnsaver-1.2.4-hb9d3cd8_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxscrnsaver-1.2.4-hb9d3cd8_0.conda"
+checksum = "sha256:58e8fc1687534124832d22e102f098b5401173212ac69eb9fd96b16a3e2c8cb2"
+
+[conda-packages.linux-x64."xorg-libxtst-1.2.6-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxtst-1.2.6-h7cc23a3_0.conda"
+checksum = "sha256:9d8e7a2db860da3f362284650b447a96688b834bdb3122707b04bae512a1a178"
+
+[conda-packages.linux-x64."zstd-1.6.0-h5c3369b_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/zstd-1.6.0-h5c3369b_0.conda"
+checksum = "sha256:9be09472e95d66a2785b4cea74e7705b3da1e31202d5fcf6127aaa4d8557eb61"
+
+[conda-packages.linux-x64-musl."_openmp_mutex-4.5-20_gnu@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/_openmp_mutex-4.5-20_gnu.conda"
+checksum = "sha256:1dd3fffd892081df9726d7eb7e0dea6198962ba775bd88842135a4ddb4deb3c9"
+
+[conda-packages.linux-x64-musl."alsa-lib-1.2.16.1-h7cc23a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/alsa-lib-1.2.16.1-h7cc23a3_1.conda"
+checksum = "sha256:a35bddac04be093769e81814465a537961c6ed0f8d3cc23d6dce6ecdfaf71821"
+
+[conda-packages.linux-x64-musl."aom-3.9.1-hac33072_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/aom-3.9.1-hac33072_0.conda"
+checksum = "sha256:b08ef033817b5f9f76ce62dfcac7694e7b6b4006420372de22494503decac855"
+
+[conda-packages.linux-x64-musl."bzip2-1.0.8-hda65f42_10@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/bzip2-1.0.8-hda65f42_10.conda"
+checksum = "sha256:1a0d382c515ebf55f8ee1f38c8b81bc95af5c2acc42ad53b66bc5df932032f96"
+
+[conda-packages.linux-x64-musl."ca-certificates-2026.11.20-hbd8a1cb_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/ca-certificates-2026.11.20-hbd8a1cb_0.conda"
+checksum = "sha256:8c104262bf331b14478e36c6cedd63b558d4b7ff96f218742a91878353edeed1"
+
+[conda-packages.linux-x64-musl."cairo-1.18.6-h9f5ca07_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/cairo-1.18.6-h9f5ca07_2.conda"
+checksum = "sha256:168d9e5486a06b96eafe59cfedfd76f9631f2bbcab133eed6cca2431467208b6"
+
+[conda-packages.linux-x64-musl."dav1d-1.2.1-hd590300_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/dav1d-1.2.1-hd590300_0.conda"
+checksum = "sha256:22053a5842ca8ee1cf8e1a817138cdb5e647eb2c46979f84153f6ad7bde73020"
+
+[conda-packages.linux-x64-musl."dbus-1.16.2-he8c428d_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/dbus-1.16.2-he8c428d_2.conda"
+checksum = "sha256:87a0a42d4ccc527597eff3234509dfb03e0d9bf67d5e2b6fc758e2ef389d8abe"
+
+[conda-packages.linux-x64-musl."font-ttf-dejavu-sans-mono-2.37-hab24e00_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-dejavu-sans-mono-2.37-hab24e00_0.tar.bz2"
+checksum = "sha256:58d7f40d2940dd0a8aa28651239adbf5613254df0f75789919c4e6762054403b"
+
+[conda-packages.linux-x64-musl."font-ttf-inconsolata-3.000-h77eed37_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-inconsolata-3.000-h77eed37_0.tar.bz2"
+checksum = "sha256:c52a29fdac682c20d252facc50f01e7c2e7ceac52aa9817aaf0bb83f7559ec5c"
+
+[conda-packages.linux-x64-musl."font-ttf-source-code-pro-2.038-h77eed37_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-source-code-pro-2.038-h77eed37_0.tar.bz2"
+checksum = "sha256:00925c8c055a2275614b4d983e1df637245e19058d79fc7dd1a93b8d9fb4b139"
+
+[conda-packages.linux-x64-musl."font-ttf-ubuntu-0.83-h77eed37_4@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/font-ttf-ubuntu-0.83-h77eed37_4.conda"
+checksum = "sha256:a7384ac883b1acf492fd1aef27431f0f1a647bbb8b5709a1bfab11b0a765f5e5"
+
+[conda-packages.linux-x64-musl."fontconfig-2.18.4-h4db4eae_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/fontconfig-2.18.4-h4db4eae_0.conda"
+checksum = "sha256:0bc4c652727b3f9002d6a04c58823a3afc48ecd8c09b1ce5b2760bb5978d192e"
+
+[conda-packages.linux-x64-musl."fonts-conda-ecosystem-1-0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/fonts-conda-ecosystem-1-0.tar.bz2"
+checksum = "sha256:a997f2f1921bb9c9d76e6fa2f6b408b7fa549edd349a77639c9fe7a23ea93e61"
+
+[conda-packages.linux-x64-musl."fonts-conda-forge-1-hc364b38_1@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/fonts-conda-forge-1-hc364b38_1.conda"
+checksum = "sha256:54eea8469786bc2291cc40bca5f46438d3e062a399e8f53f013b6a9f50e98333"
+
+[conda-packages.linux-x64-musl."freetype-2.15.0-ha770c72_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/freetype-2.15.0-ha770c72_0.conda"
+checksum = "sha256:bd4790c10285fcef01639075cce78e601dd815e26ecb87ea01f6e6f3f51da800"
+
+[conda-packages.linux-x64-musl."fribidi-1.0.18-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/fribidi-1.0.18-h7cc23a3_0.conda"
+checksum = "sha256:6cabdf62dad4973ef0fe8b0d80c4b5b5d76ac9249da91f26f663cb44acdcc6a1"
+
+[conda-packages.linux-x64-musl."gdk-pixbuf-2.44.8-he37c42e_4@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/gdk-pixbuf-2.44.8-he37c42e_4.conda"
+checksum = "sha256:aab954771c322e156de5dde28a253df590f80fdc4dab699358a3d07a565b5e1c"
+
+[conda-packages.linux-x64-musl."glslang-16.7.0-h980caa0_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/glslang-16.7.0-h980caa0_0.conda"
+checksum = "sha256:679bb66ae89926bf34f50e17293e96cfef3e12626cf45a9a4833af2f6461d534"
+
+[conda-packages.linux-x64-musl."gmp-6.3.0-hfd2156b_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/gmp-6.3.0-hfd2156b_3.conda"
+checksum = "sha256:f36c336efc874f346a53a9011f67e997f9faac505562cc18c13b6d399cfe61c7"
+
+[conda-packages.linux-x64-musl."graphite2-1.3.15-h54a6638_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/graphite2-1.3.15-h54a6638_1.conda"
+checksum = "sha256:7fa3b6a9c081fa3e545573152a788d061a0a0ba57df7251cc0f4f75225fc93e7"
+
+[conda-packages.linux-x64-musl."harfbuzz-15.2.0-ha770c72_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/harfbuzz-15.2.0-ha770c72_0.conda"
+checksum = "sha256:3625d87cdd8426e32c2d320774e97ce0e7619e35168f5bf0ad5b6a274cfd2800"
+
+[conda-packages.linux-x64-musl."icu-79.1-py314hb486520_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/icu-79.1-py314hb486520_0.conda"
+checksum = "sha256:9a339bedff62e63bb949383edc656956abef1f23663c879f7fcb66a004a18ef9"
+
+[conda-packages.linux-x64-musl."intel-gmmlib-22.10.2-h7148c6a_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/intel-gmmlib-22.10.2-h7148c6a_0.conda"
+checksum = "sha256:a916de0f52de5ce16dc7869ca433dc420be55cae6a04592333ae9923545aa096"
+
+[conda-packages.linux-x64-musl."intel-media-driver-26.1.6-hecca717_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/intel-media-driver-26.1.6-hecca717_0.conda"
+checksum = "sha256:7cbd7fda22db70c64af64c9173434a4ede58e4f220bda52a044e469aa94c65cb"
+
+[conda-packages.linux-x64-musl."lame-3.100-h166bdaf_1003@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/lame-3.100-h166bdaf_1003.tar.bz2"
+checksum = "sha256:aad2a703b9d7b038c0f745b853c6bb5f122988fe1a7a096e0e606d9cbec4eaab"
+
+[conda-packages.linux-x64-musl."lcms2-2.20-h9073bf1_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/lcms2-2.20-h9073bf1_0.conda"
+checksum = "sha256:f19bd0697093c5ba8b459f02dd3d21c5d953dc49db185fdf7a159153f7e3b7fd"
+
+[conda-packages.linux-x64-musl."lerc-4.3.0-he78707d_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/lerc-4.3.0-he78707d_0.conda"
+checksum = "sha256:467aa52e9ba7a438f17944909e1904399eab863778ab501cf271e30cfa4bc6f3"
+
+[conda-packages.linux-x64-musl."level-zero-1.36.0-h7148c6a_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/level-zero-1.36.0-h7148c6a_0.conda"
+checksum = "sha256:054b8626a9e41edf61e228a37fcb3ff0f6e7a498da52d6e8a6709cec2c0d1e01"
+
+[conda-packages.linux-x64-musl."libabseil-20260107.1-cxx17_h7b12aa8_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libabseil-20260107.1-cxx17_h7b12aa8_0.conda"
+checksum = "sha256:a7a4481a4d217a3eadea0ec489826a69070fcc3153f00443aa491ed21527d239"
+
+[conda-packages.linux-x64-musl."libass-0.17.4-h96ad9f0_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libass-0.17.4-h96ad9f0_0.conda"
+checksum = "sha256:035eb8b54e03e72e42ef707420f9979c7427776ea99e0f1e3c969f92eb573f19"
+
+[conda-packages.linux-x64-musl."libbrotlicommon-1.2.1-h39a168f_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libbrotlicommon-1.2.1-h39a168f_1.conda"
+checksum = "sha256:c8e66e6987a9c604e4677cb044331039296b4824b0bab566d3ad0b6932eb613e"
+
+[conda-packages.linux-x64-musl."libbrotlidec-1.2.1-ha411449_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libbrotlidec-1.2.1-ha411449_1.conda"
+checksum = "sha256:1c405e036e77b5ebdb5aec61cc3b36741fee0c96fe4d12509df255302d3d5c68"
+
+[conda-packages.linux-x64-musl."libbrotlienc-1.2.1-h018ffa1_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libbrotlienc-1.2.1-h018ffa1_1.conda"
+checksum = "sha256:f4546e1adc9edd339edf19c602ea6e1fdad7b6e9317e891c3db69fdbdbf2c7d0"
+
+[conda-packages.linux-x64-musl."libcap-2.78-h084b8d7_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libcap-2.78-h084b8d7_1.conda"
+checksum = "sha256:8cb25174d6b6fac95d31e86cfe41faffc8ee9dacbf2bfd22e6c23377e8f338c1"
+
+[conda-packages.linux-x64-musl."libdeflate-1.27-h3e2fecd_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libdeflate-1.27-h3e2fecd_0.conda"
+checksum = "sha256:2763640874e9a6b17ab691c079aef9a1e2ad12a22b3239b8e9c16f84675d5575"
+
+[conda-packages.linux-x64-musl."libdovi-3.4.0-h39d0f39_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libdovi-3.4.0-h39d0f39_1.conda"
+checksum = "sha256:2b662358b456aab29e0c4b0e2b476d559fbc4639665cd32ebea66cc3f796fbd2"
+
+[conda-packages.linux-x64-musl."libdrm-2.4.134-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libdrm-2.4.134-h7cc23a3_0.conda"
+checksum = "sha256:670145ee5beb3babe4cf9870bd41a228542cc8df78a08c3c08f29cae8b6e57df"
+
+[conda-packages.linux-x64-musl."libegl-1.7.0-ha4b6fd6_5@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libegl-1.7.0-ha4b6fd6_5.conda"
+checksum = "sha256:13d3fde9c1dcf254968cc70652222a43f25d04e69555ccf855553110e753288e"
+
+[conda-packages.linux-x64-musl."libexpat-2.11.0-hd2095e1_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libexpat-2.11.0-hd2095e1_0.conda"
+checksum = "sha256:f81a13d80aa62aa6cba1ab54cce5262eea4f2a05979a0c35d0fe979f0ea94600"
+
+[conda-packages.linux-x64-musl."libffi-3.7.0-h81df57d_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libffi-3.7.0-h81df57d_1.conda"
+checksum = "sha256:c8c7583ef063bc3c430f1d48298e5ad24f796a35c22ed5b14183325825a61106"
+
+[conda-packages.linux-x64-musl."libflac-1.5.0-he200343_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libflac-1.5.0-he200343_1.conda"
+checksum = "sha256:e755e234236bdda3d265ae82e5b0581d259a9279e3e5b31d745dc43251ad64fb"
+
+[conda-packages.linux-x64-musl."libfreetype-2.15.0-ha770c72_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libfreetype-2.15.0-ha770c72_0.conda"
+checksum = "sha256:e57e404fda60d34374eb7c7bce217af9d42c54c4cccfc7b37efceffa15bb8794"
+
+[conda-packages.linux-x64-musl."libfreetype6-2.15.0-h5e6c136_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libfreetype6-2.15.0-h5e6c136_0.conda"
+checksum = "sha256:62c78e23a7493fb6552906b6fed459817a1185f54e98b461db061f1cfef918a5"
+
+[conda-packages.linux-x64-musl."libgcc-16.2.0-ha9f2e26_7@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libgcc-16.2.0-ha9f2e26_7.conda"
+checksum = "sha256:e031634c3a928f9594eba868bc46ef5230d6571a364a0c63215b06c4563bfcea"
+
+[conda-packages.linux-x64-musl."libgcc-ng-16.2.0-h69a702a_7@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libgcc-ng-16.2.0-h69a702a_7.conda"
+checksum = "sha256:03b54d7008de080a17cc2174b0e4acd6d06e1c981b2eb19846f46d8f59966034"
+
+[conda-packages.linux-x64-musl."libgl-1.7.0-ha4b6fd6_5@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libgl-1.7.0-ha4b6fd6_5.conda"
+checksum = "sha256:7b2e7e31e8a4f5a01c45ecadcd8aa68c8f733b035240bc7ba9881835ef4bf7b4"
+
+[conda-packages.linux-x64-musl."libglib-2.90.2-hb382ddc_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libglib-2.90.2-hb382ddc_0.conda"
+checksum = "sha256:49b89a4bfc35cc2bdf2cdc227e1a7e5caf77be7da444b52459511174d0e2dc96"
+
+[conda-packages.linux-x64-musl."libglvnd-1.7.0-ha4b6fd6_5@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libglvnd-1.7.0-ha4b6fd6_5.conda"
+checksum = "sha256:6eb77601a44b78c4631d886d54ef54f321c2bdc69fdefc4065a1e0491f030c76"
+
+[conda-packages.linux-x64-musl."libglx-1.7.0-ha4b6fd6_5@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libglx-1.7.0-ha4b6fd6_5.conda"
+checksum = "sha256:d1f0d51aea6bcc5d915969cbed32e72a8ed6a95931b87357ef8d0866573688c4"
+
+[conda-packages.linux-x64-musl."libgomp-16.2.0-he0feb66_7@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libgomp-16.2.0-he0feb66_7.conda"
+checksum = "sha256:92a0bb350c7be6a4eedcb4e111c60aefd176018e6b1c009a6e025dbe9bbcd758"
+
+[conda-packages.linux-x64-musl."libharfbuzz-15.2.0-h3ca84f1_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libharfbuzz-15.2.0-h3ca84f1_0.conda"
+checksum = "sha256:f8a12d4735e63866f5e6c3a5bbd35623b0fe34fafb45c7e15ce0a60353dbc13b"
+
+[conda-packages.linux-x64-musl."libharfbuzz-devel-15.2.0-h3ca84f1_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libharfbuzz-devel-15.2.0-h3ca84f1_0.conda"
+checksum = "sha256:d0b233acc84dfeebb9cb013978d393267f8f80de022a0a76a558f0c06b8137eb"
+
+[conda-packages.linux-x64-musl."libhwloc-2.15.0-default_hd7c4d0c_1001@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libhwloc-2.15.0-default_hd7c4d0c_1001.conda"
+checksum = "sha256:a140f8b94caad6ea27e9deba66a74ae2566976591db8a867677c652add6ee5a0"
+
+[conda-packages.linux-x64-musl."libhwy-1.4.0-h57c4cff_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libhwy-1.4.0-h57c4cff_2.conda"
+checksum = "sha256:06ab9eb5db305b29f0f671dced4a43eca4b0c1990351bad963d25341057f74d4"
+
+[conda-packages.linux-x64-musl."libiconv-1.18-h0cb94f2_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libiconv-1.18-h0cb94f2_3.conda"
+checksum = "sha256:f943117edb9cd4d9c61cc972eee5a34291dc55ea7a6e9e38da104995841cbcb6"
+
+[conda-packages.linux-x64-musl."libjpeg-turbo-3.2.1-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libjpeg-turbo-3.2.1-h7cc23a3_0.conda"
+checksum = "sha256:2f7d092a3212884825c43814575225fde8a9190611bc0e38c55e0dae45e329ac"
+
+[conda-packages.linux-x64-musl."libjxl-0.11.2-h174a0a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libjxl-0.11.2-h174a0a3_1.conda"
+checksum = "sha256:0c8a78c6a42a6e4c6de3a5e82d692f60400d43f4cc80591745f28b37daad9c70"
+
+[conda-packages.linux-x64-musl."liblzma-5.8.5-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/liblzma-5.8.5-h7cc23a3_0.conda"
+checksum = "sha256:1c8eed71afb44eb91bb021853327bf9ae32d42087cb099a2af129000b1cebabb"
+
+[conda-packages.linux-x64-musl."libogg-1.3.5-hebe6cf0_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libogg-1.3.5-hebe6cf0_2.conda"
+checksum = "sha256:d4c3343cc58f55a7f919e874ef3a3227db5adc77b79d281e22bb37db47d6c6b6"
+
+[conda-packages.linux-x64-musl."libopenvino-2026.0.0-hb56ce9e_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-2026.0.0-hb56ce9e_1.conda"
+checksum = "sha256:a396a2d1aa267f21c98717ac097138b32e41e4c40ae501729bded3801476eeb5"
+
+[conda-packages.linux-x64-musl."libopenvino-auto-batch-plugin-2026.0.0-hd85de46_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-auto-batch-plugin-2026.0.0-hd85de46_1.conda"
+checksum = "sha256:286de85805dc69ce0bd25367ae2a20c8096ddef35eb2483474eb246dacd5387e"
+
+[conda-packages.linux-x64-musl."libopenvino-auto-plugin-2026.0.0-hd85de46_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-auto-plugin-2026.0.0-hd85de46_1.conda"
+checksum = "sha256:9988ed6339a5eb044ae8d079e2b22f5a310c41e49a0cf716057f30b21ef9cec2"
+
+[conda-packages.linux-x64-musl."libopenvino-hetero-plugin-2026.0.0-hd41364c_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-hetero-plugin-2026.0.0-hd41364c_1.conda"
+checksum = "sha256:c7db498aeda5b0f36b347f4211b93b66ba108faaf54157a08bae8fa3c3af5f81"
+
+[conda-packages.linux-x64-musl."libopenvino-intel-cpu-plugin-2026.0.0-hb56ce9e_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-intel-cpu-plugin-2026.0.0-hb56ce9e_1.conda"
+checksum = "sha256:01a28c0bd1f205b3800e7759e30bc8e8a75836e0d5a73a745b4da42837bbb174"
+
+[conda-packages.linux-x64-musl."libopenvino-intel-gpu-plugin-2026.0.0-hb56ce9e_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-intel-gpu-plugin-2026.0.0-hb56ce9e_1.conda"
+checksum = "sha256:720b87e1d5f1a10c577e040d4bf425072a978e925c6dfab8b1551bc848007c94"
+
+[conda-packages.linux-x64-musl."libopenvino-intel-npu-plugin-2026.0.0-hb56ce9e_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-intel-npu-plugin-2026.0.0-hb56ce9e_1.conda"
+checksum = "sha256:df7eb2b23a1af38f2cd2281353309f2e2a04da1374ecedc7c6745c2a67ba617c"
+
+[conda-packages.linux-x64-musl."libopenvino-ir-frontend-2026.0.0-hd41364c_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-ir-frontend-2026.0.0-hd41364c_1.conda"
+checksum = "sha256:8e7356b0b80b3f180615e264694d6811d388b210155d419553ff64e42f78ffa0"
+
+[conda-packages.linux-x64-musl."libopenvino-onnx-frontend-2026.0.0-h7a07914_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-onnx-frontend-2026.0.0-h7a07914_1.conda"
+checksum = "sha256:35a68214201e807bd9a31f94e618cb6a5385198e89eef46dde6c122cff77da58"
+
+[conda-packages.linux-x64-musl."libopenvino-paddle-frontend-2026.0.0-h7a07914_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-paddle-frontend-2026.0.0-h7a07914_1.conda"
+checksum = "sha256:cb37b717480207a66443a93d4342cf88210a74c0820fc0edd70e4fc791a64779"
+
+[conda-packages.linux-x64-musl."libopenvino-pytorch-frontend-2026.0.0-hecca717_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-pytorch-frontend-2026.0.0-hecca717_1.conda"
+checksum = "sha256:086469e5cd8bfde48975fe8641a7d6924e3da00d75dd06c99e03a78df03a0568"
+
+[conda-packages.linux-x64-musl."libopenvino-tensorflow-frontend-2026.0.0-h78e8023_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-tensorflow-frontend-2026.0.0-h78e8023_1.conda"
+checksum = "sha256:3a9a404bc9fd39e7395d49f4bd8facb58a01a31aeceabe8723a9d4f8eb5cc381"
+
+[conda-packages.linux-x64-musl."libopenvino-tensorflow-lite-frontend-2026.0.0-hecca717_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopenvino-tensorflow-lite-frontend-2026.0.0-hecca717_1.conda"
+checksum = "sha256:e7cee37c92ed0b62c0458c13937b6ad66319f1879f236a31c3a67391a999f429"
+
+[conda-packages.linux-x64-musl."libopus-1.6.1-hebe6cf0_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libopus-1.6.1-hebe6cf0_1.conda"
+checksum = "sha256:82873b6c8478e19ab7aef0828ad3619b6633ad185a90a52f39dcb2c30c0c075e"
+
+[conda-packages.linux-x64-musl."libpango-1.58.2-hce4e988_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libpango-1.58.2-hce4e988_3.conda"
+checksum = "sha256:251dfa10f843dfb14ccc8c33d7ec0f18ac75f51be119100f65468a046b1b33ce"
+
+[conda-packages.linux-x64-musl."libpango-devel-1.58.2-h317d9d0_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libpango-devel-1.58.2-h317d9d0_3.conda"
+checksum = "sha256:75df9cf6e8c8b94648beaa8c7bf0d3c1efd7c3e0ebfb26529e415185a065c2a3"
+
+[conda-packages.linux-x64-musl."libpciaccess-0.19-hb03c661_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libpciaccess-0.19-hb03c661_1.conda"
+checksum = "sha256:addc80c69d362a9e6c40305c493139a8e9ee504b2f45a6687dbdaa9da3c6183c"
+
+[conda-packages.linux-x64-musl."libplacebo-7.351.0-h9eeb4b2_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libplacebo-7.351.0-h9eeb4b2_2.conda"
+checksum = "sha256:e27f76ffb722e3594560febde4b984a2194b8b08266274cee0ced4bcb760072d"
+
+[conda-packages.linux-x64-musl."libpng-1.6.59-h922cc85_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libpng-1.6.59-h922cc85_0.conda"
+checksum = "sha256:c7381be8ef713501f6cd2f5ad473e401f2edeaec3c46788296b8dbf0de165e15"
+
+[conda-packages.linux-x64-musl."libprotobuf-6.33.5-h538a264_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libprotobuf-6.33.5-h538a264_2.conda"
+checksum = "sha256:eb296398f05e3c1d0df2b616e7dd58b1d764540b5241ecf796480cdf82b29d2a"
+
+[conda-packages.linux-x64-musl."librsvg-2.62.4-ha427ee3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/librsvg-2.62.4-ha427ee3_0.conda"
+checksum = "sha256:b8036adad17ceddcef416790131492fd236d34c64a0b2754934903087fa84279"
+
+[conda-packages.linux-x64-musl."libsndfile-1.2.2-hc7d488a_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libsndfile-1.2.2-hc7d488a_2.conda"
+checksum = "sha256:57cb5f92110324c04498b96563211a1bca6a74b2918b1e8df578bfed03cc32e4"
+
+[conda-packages.linux-x64-musl."libstdcxx-16.2.0-h934c35e_7@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libstdcxx-16.2.0-h934c35e_7.conda"
+checksum = "sha256:fa7018298629fc429971fffd6ecba3d27a7b02e4e890d6a93ea01ffebe8cb745"
+
+[conda-packages.linux-x64-musl."libstdcxx-ng-16.2.0-hdf11a46_7@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libstdcxx-ng-16.2.0-hdf11a46_7.conda"
+checksum = "sha256:337f481db36cc357884f05f404ccd1b3a7e0fc1ee48ec5c884e4281d213bc863"
+
+[conda-packages.linux-x64-musl."libsystemd0-262.2-h26e0ef7_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libsystemd0-262.2-h26e0ef7_2.conda"
+checksum = "sha256:224e65feded17aeedbb354c089b838151c6c77c5a6dfc539853d92fa9cdff8a1"
+
+[conda-packages.linux-x64-musl."libtiff-4.7.2-h57b6509_4@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libtiff-4.7.2-h57b6509_4.conda"
+checksum = "sha256:8f75380893a07377126dd6577e9623036971b5876200a8e7ffb431cbb3966667"
+
+[conda-packages.linux-x64-musl."libudev1-262.2-h26e0ef7_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libudev1-262.2-h26e0ef7_2.conda"
+checksum = "sha256:51c67099da7e0845b30b172c786f1f0ed8694f2998c3a0e06aaced3d4947aea7"
+
+[conda-packages.linux-x64-musl."libunwind-1.8.3-hd2e8b67_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libunwind-1.8.3-hd2e8b67_1.conda"
+checksum = "sha256:298ad2cd734582f2f21b4026fe8d1856b3b2e8d2a673a21a31b965adf3b54750"
+
+[conda-packages.linux-x64-musl."liburing-2.15-h4dbf13b_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/liburing-2.15-h4dbf13b_1.conda"
+checksum = "sha256:0f7961657a5bb65704d5de163c6a4405b6d5a922f8b94443fceec9682f744be0"
+
+[conda-packages.linux-x64-musl."libusb-1.0.30-h0d1bbbc_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libusb-1.0.30-h0d1bbbc_1.conda"
+checksum = "sha256:e4a2807bf3306672f2f91f481e347d8d5d24e786130123cffe36a3d0d282d87e"
+
+[conda-packages.linux-x64-musl."libuuid-2.42.4-hcfc3c73_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libuuid-2.42.4-hcfc3c73_1.conda"
+checksum = "sha256:0e2e8f2daa9306e67f046e31092d637431d8cf0a26c407ab22401d108c2d4631"
+
+[conda-packages.linux-x64-musl."libva-2.24.1-hb83e432_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libva-2.24.1-hb83e432_1.conda"
+checksum = "sha256:ce7fbe2855257467196613b9fa2bdedb36d4fc3419c43804e52cfe9eb094a35e"
+
+[conda-packages.linux-x64-musl."libvorbis-1.3.7-h54a6638_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libvorbis-1.3.7-h54a6638_2.conda"
+checksum = "sha256:ca494c99c7e5ecc1b4cd2f72b5584cef3d4ce631d23511184411abcbb90a21a5"
+
+[conda-packages.linux-x64-musl."libvpl-2.16.0-h54a6638_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libvpl-2.16.0-h54a6638_0.conda"
+checksum = "sha256:38850657dd6835613ef16b34895a54bea98bc7639db6a649c886b331635714fc"
+
+[conda-packages.linux-x64-musl."libvpx-1.15.2-hd2095e1_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libvpx-1.15.2-hd2095e1_1.conda"
+checksum = "sha256:fa57017db022e72a4bf7f0136998340fff87a1f1304b4f6c91d9947ff2fdc9e4"
+
+[conda-packages.linux-x64-musl."libvulkan-loader-1.4.363.0-h0e34353_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libvulkan-loader-1.4.363.0-h0e34353_0.conda"
+checksum = "sha256:3d15bb590ffb7ee6fdf9cd68333879312c53fbbd0e0780406aee2c0cea4e6fa2"
+
+[conda-packages.linux-x64-musl."libwebp-base-1.6.0-hd42ef1d_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libwebp-base-1.6.0-hd42ef1d_1.conda"
+checksum = "sha256:8415001414f488c85b72b9d8cc2071dfb3981a47bc3c8eb56ef91a57d12eae7f"
+
+[conda-packages.linux-x64-musl."libxcb-1.17.0-hb83e432_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libxcb-1.17.0-hb83e432_3.conda"
+checksum = "sha256:38021f35547021762c04860d1c9f2d3186b83e090e5f1773216045de06cf10cc"
+
+[conda-packages.linux-x64-musl."libxkbcommon-1.13.2-h59c2f34_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libxkbcommon-1.13.2-h59c2f34_2.conda"
+checksum = "sha256:156fdf41b9f3efc54c077b5b8570b810a87800b978c12348c27ec6e0ddc20359"
+
+[conda-packages.linux-x64-musl."libxml2-16-2.15.4-h8e18bcb_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libxml2-16-2.15.4-h8e18bcb_2.conda"
+checksum = "sha256:3b856d9f0aebb61e94c5ad92796f176438f62e14054f2ce98674fabbab37adb3"
+
+[conda-packages.linux-x64-musl."libxml2-2.15.4-he62e462_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libxml2-2.15.4-he62e462_2.conda"
+checksum = "sha256:e1984aba9fc49279cc458bb9871f89f2a8dec244bcb2db3e33a71bf079907ec4"
+
+[conda-packages.linux-x64-musl."libzlib-1.3.2-hc0fcb76_4@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/libzlib-1.3.2-hc0fcb76_4.conda"
+checksum = "sha256:0b0ff174da9faea7d76cbb844cc6bc566a1bb2ab7a03d1d4d2959ea984d247c3"
+
+[conda-packages.linux-x64-musl."mpg123-1.32.9-h8142553_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/mpg123-1.32.9-h8142553_0.conda"
+checksum = "sha256:72393d525761389d0225534d20f4cd917e255704f337f84939b74464d9bc6acb"
+
+[conda-packages.linux-x64-musl."ocl-icd-2.3.4-hb03c661_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/ocl-icd-2.3.4-hb03c661_1.conda"
+checksum = "sha256:75f3bf733523a338f73d6c276c4a26634877cd970edb558f2769d9fa52b100a9"
+
+[conda-packages.linux-x64-musl."opencl-headers-2025.06.13-hecca717_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/opencl-headers-2025.06.13-hecca717_0.conda"
+checksum = "sha256:8de2f0cd8a659b01abf86e7fbb8cea4f28ada62fd288429a2bbc040db1b98dd0"
+
+[conda-packages.linux-x64-musl."openh264-2.6.0-h8c49934_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/openh264-2.6.0-h8c49934_2.conda"
+checksum = "sha256:6d54eeb307488f725a8f14af955467249735fa69ffd822763e53784aff05b8a3"
+
+[conda-packages.linux-x64-musl."openssl-3.6.5-h781a0a9_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/openssl-3.6.5-h781a0a9_0.conda"
+checksum = "sha256:9c1533f1cf784f0e250919c0c9762d0b0e6bc727a79290ffb7cea1ceca1d038c"
+
+[conda-packages.linux-x64-musl."pango-1.58.2-h2f58602_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pango-1.58.2-h2f58602_3.conda"
+checksum = "sha256:255c7311441dddee7858279b799156387a6719d3a114dce861cbf379f6fb9d6e"
+
+[conda-packages.linux-x64-musl."pcre2-10.49-h8b3dc9c_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pcre2-10.49-h8b3dc9c_0.conda"
+checksum = "sha256:63784a2dd0231cf8944b31a781b4ebab48954a94cd455d13585874370e46b658"
+
+[conda-packages.linux-x64-musl."pixman-0.46.4-h54a6638_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pixman-0.46.4-h54a6638_3.conda"
+checksum = "sha256:829d8288764282de5a9f7b9169acb75cc7dc0b6c3fe2535cfe87dea3436bbc5d"
+
+[conda-packages.linux-x64-musl."pthread-stubs-0.4-h7cc23a3_1004@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pthread-stubs-0.4-h7cc23a3_1004.conda"
+checksum = "sha256:4a44fd00ea73b79ca2c89b0727b9ccf61c506ead71e67a9abfa4c590042b5a4a"
+
+[conda-packages.linux-x64-musl."pugixml-1.15-h3f63f65_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pugixml-1.15-h3f63f65_0.conda"
+checksum = "sha256:23c98a5000356e173568dc5c5770b53393879f946f3ace716bbdefac2a8b23d2"
+
+[conda-packages.linux-x64-musl."pulseaudio-client-17.0-hb10c1b2_4@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/pulseaudio-client-17.0-hb10c1b2_4.conda"
+checksum = "sha256:a044cfac9027a058bd6e59b6a514a6f08d735c85156bd30d577a5fd07f87581f"
+
+[conda-packages.linux-x64-musl."sdl2-2.32.56-hee9eb32_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/sdl2-2.32.56-hee9eb32_1.conda"
+checksum = "sha256:2d4486899f0f099a4ed061d1502895fe65006812e64b896a95a425bad7d83088"
+
+[conda-packages.linux-x64-musl."sdl3-3.4.22-h8e1bbd5_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/sdl3-3.4.22-h8e1bbd5_0.conda"
+checksum = "sha256:5470e866348ed792dd2e1e4b7f3c3c938005c67fbf423a6af54c34c53c5b62f7"
+
+[conda-packages.linux-x64-musl."shaderc-2025.5-h718be3e_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/shaderc-2025.5-h718be3e_1.conda"
+checksum = "sha256:0c2d6f24ee2b614ee1da4d7d99cc9944ea1ace65455a47d48d8c1f726317168a"
+
+[conda-packages.linux-x64-musl."snappy-1.2.2-h34e00bb_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/snappy-1.2.2-h34e00bb_2.conda"
+checksum = "sha256:8635d10c7f127808b09c0c8e77b21a255829e0934e49326548c949f7e0551f09"
+
+[conda-packages.linux-x64-musl."spirv-tools-2026.4-h7148c6a_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/spirv-tools-2026.4-h7148c6a_2.conda"
+checksum = "sha256:e8791349946b2c98ffa5cc67cf1525931e066aef8a01800d6f7c151444a3f052"
+
+[conda-packages.linux-x64-musl."svt-av1-4.0.1-hecca717_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/svt-av1-4.0.1-hecca717_0.conda"
+checksum = "sha256:4a1d2005153b9454fc21c9bad1b539df189905be49e851ec62a6212c2e045381"
+
+[conda-packages.linux-x64-musl."tbb-2023.2.0-haa8c3ee_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/tbb-2023.2.0-haa8c3ee_0.conda"
+checksum = "sha256:5f95cb083354fbd84da9a6e80413bd00a36981487c70a0adefd64bc583f327ce"
+
+[conda-packages.linux-x64-musl."tcm-1.6.0-haa8c3ee_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/tcm-1.6.0-haa8c3ee_0.conda"
+checksum = "sha256:3ee5f1a172a0d4d97674de8ea07e75c1916d9ed7514bbc24142c9b88adc396fe"
+
+[conda-packages.linux-x64-musl."wayland-1.26.0-hc1c935e_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/wayland-1.26.0-hc1c935e_2.conda"
+checksum = "sha256:df65b987979e6d7f88e756494da5a230d4f2d08d17437d04eecd35559c3a04e4"
+
+[conda-packages.linux-x64-musl."wayland-protocols-1.50-hd8ed1ab_0@18d15a582b33db35de5b9b2165de46b2"]
+url = "https://conda.anaconda.org/conda-forge/noarch/wayland-protocols-1.50-hd8ed1ab_0.conda"
+checksum = "sha256:9061869103bf527526ccecfb217f0b9b553104fd6aee0fb91cafcd6ef6a5ff8f"
+
+[conda-packages.linux-x64-musl."x264-1!164.3095-pl5321h63c0a64_3@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/x264-1!164.3095-pl5321h63c0a64_3.conda"
+checksum = "sha256:4a9f0f54bc10d3bf2e0bde433672942be0bc7f561457b7902a44fbb8d51d3efb"
+
+[conda-packages.linux-x64-musl."x265-3.5-h73f68a7_4@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/x265-3.5-h73f68a7_4.conda"
+checksum = "sha256:fbf129786d8ed8949bddad9959c5edae25dc968efbe43a6567625f66d4bcf3b2"
+
+[conda-packages.linux-x64-musl."xkeyboard-config-2.48-hebe6cf0_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xkeyboard-config-2.48-hebe6cf0_1.conda"
+checksum = "sha256:5d803109509756b39e018b780746ed4210cff640eb428fd58fa6c64c9c15ae6b"
+
+[conda-packages.linux-x64-musl."xorg-libice-1.1.2-h280c20c_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libice-1.1.2-h280c20c_0.conda"
+checksum = "sha256:49b532d1df875c6749d9078b56a76f3f5db49a5abe0ca620b593ed474ef0ebf1"
+
+[conda-packages.linux-x64-musl."xorg-libsm-1.2.6-h0d788c3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libsm-1.2.6-h0d788c3_1.conda"
+checksum = "sha256:ef907caee0665cf3b0f775602cc50e388e3bade8ce22ecade0873ff26604b2fd"
+
+[conda-packages.linux-x64-musl."xorg-libx11-1.8.14-hb83e432_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libx11-1.8.14-hb83e432_0.conda"
+checksum = "sha256:1815dc9900bf3a4678caeb343bccbbc74cd5e5a5ff3f6e0a2c01c5e19cd9d30b"
+
+[conda-packages.linux-x64-musl."xorg-libxau-1.0.12-h7cc23a3_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxau-1.0.12-h7cc23a3_2.conda"
+checksum = "sha256:3ec065b94554dc48a4ca582a960a5484bc166b26e83ce0954653e08d17e8bd53"
+
+[conda-packages.linux-x64-musl."xorg-libxcursor-1.2.3-h7cc23a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxcursor-1.2.3-h7cc23a3_1.conda"
+checksum = "sha256:5a819cd8d06656559349175be63bab398947e9755fe54692fab1bfab5385211a"
+
+[conda-packages.linux-x64-musl."xorg-libxdmcp-1.1.5-h7cc23a3_2@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxdmcp-1.1.5-h7cc23a3_2.conda"
+checksum = "sha256:8a095df9bc1d2e50f2504ce8858a047ae29ea634aad6cc0b43298c63361da6d9"
+
+[conda-packages.linux-x64-musl."xorg-libxext-1.3.7-h7cc23a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxext-1.3.7-h7cc23a3_1.conda"
+checksum = "sha256:aa9bbe8b278aacc194e280ff5037f9f9a1f2c5b33ed97de8e7f01cfbe90dda43"
+
+[conda-packages.linux-x64-musl."xorg-libxfixes-6.0.2-h7cc23a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxfixes-6.0.2-h7cc23a3_1.conda"
+checksum = "sha256:aec84f554fc897bf4085c7bc8b8f0740e4c224e13bca3cc51c93e7699d56f83a"
+
+[conda-packages.linux-x64-musl."xorg-libxi-1.8.4-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxi-1.8.4-h7cc23a3_0.conda"
+checksum = "sha256:bb12543188be23b6e16e478d8b550d4e60bb52dc9c6f0667a5c865ceb3e7a881"
+
+[conda-packages.linux-x64-musl."xorg-libxrandr-1.5.5-h7cc23a3_1@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxrandr-1.5.5-h7cc23a3_1.conda"
+checksum = "sha256:05a7f25d7f7f5cd32b27a019233ece97167fd8ade255bc13a0e49e53387f4c30"
+
+[conda-packages.linux-x64-musl."xorg-libxrender-0.9.13-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxrender-0.9.13-h7cc23a3_0.conda"
+checksum = "sha256:008d610d6ec1d021ad678024afd5dcf534ff84d9c1e9d2877ff36d112c89896f"
+
+[conda-packages.linux-x64-musl."xorg-libxscrnsaver-1.2.4-hb9d3cd8_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxscrnsaver-1.2.4-hb9d3cd8_0.conda"
+checksum = "sha256:58e8fc1687534124832d22e102f098b5401173212ac69eb9fd96b16a3e2c8cb2"
+
+[conda-packages.linux-x64-musl."xorg-libxtst-1.2.6-h7cc23a3_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/xorg-libxtst-1.2.6-h7cc23a3_0.conda"
+checksum = "sha256:9d8e7a2db860da3f362284650b447a96688b834bdb3122707b04bae512a1a178"
+
+[conda-packages.linux-x64-musl."zstd-1.6.0-h5c3369b_0@5ccb58a007fe5626d5765256a0c18b6f"]
+url = "https://conda.anaconda.org/conda-forge/linux-64/zstd-1.6.0-h5c3369b_0.conda"
+checksum = "sha256:9be09472e95d66a2785b4cea74e7705b3da1e31202d5fcf6127aaa4d8557eb61"
 
 [[tools.ast-grep]]
 version = "0.51.3"
 backend = "aqua:ast-grep/ast-grep"
+specifiers = ["0.51.3"]
 
 [tools.ast-grep."platforms.linux-arm64"]
 checksum = "sha256:5b44fd68e78744934b359b07badce347d4197ed50b341d50f1f99d056ecedb08"
```

### `.config/mise.toml` — a2kay → ogy

Diff stat: 1 selected file/region changed, 10 insertions(+), 18 deletions(-).

```diff
--- a2kay/.config/mise.toml
+++ ogy/.config/mise.toml
@@ -1,24 +1,16 @@
-# Every tool a2kay runs, pinned exactly (the shelf's ADR 0024); mise.lock holds a checksum per platform.
-# Install: `mise install`, then `just install`. Python is uv's (backend/.python-version); just is pinned here (ADR 0023, amended: the Python stack lives in backend/).
-# Bump a pin by commit: edit the version, run `mise lock`, commit both files.
+# Dev tools, pinned exactly. Install: `mise install`. Git is a system prerequisite.
 [tools]
 uv = "0.13.0"
-just = "1.58.0"
+shellcheck = "0.11.0"
+shfmt = "3.14.1"
+bats = "1.14.0"
+gitleaks = "8.30.1"
 prek = "0.5.5"
-gitleaks = "8.30.1"
-actionlint = "1.7.12"
-shellcheck = "0.11.0"
-hadolint = "2.15.1"
-"aqua:reteps/dockerfmt" = "0.5.4"
-# dclint is an npm package; node runs it (pinned here, so the repo does not lean on a node from elsewhere).
-node = "24.21.0"
-pnpm = "10.32.1"
-"npm:dclint" = "3.1.0"
-# compose.yml: yamlfmt formats it, Compose's own binary checks its schema and resolves its images
-# (`config`, no daemon needed), codespell spells its comments and names.
-yamlfmt = "0.21.0"
-docker-compose = "5.6.0"
+"github:tailwindlabs/tailwindcss" = "4.1.11"
+"github:biomejs/biome" = { version = "2.6.8", bin = "biome", version_prefix = "@biomejs/biome@" }
 "github:gastownhall/beads" = { version = "1.3.1", bin = "bd" }
-# Agents search with rg and bulk-edit with ast-grep (docs/agents/editing.md); pinned, so none hunts for a binary on disk.
+node = "24.22.2"
+pnpm = "12.21.0"
 ripgrep = "16.0.0"
 ast-grep = "0.51.3"
+typos = "1.52.2"
```

### `.config/mise.toml` — a2kay → delegate

Diff stat: 1 selected file/region changed, 21 insertions(+), 19 deletions(-).

```diff
--- a2kay/.config/mise.toml
+++ delegate/.config/mise.toml
@@ -1,24 +1,26 @@
-# Every tool a2kay runs, pinned exactly (the shelf's ADR 0024); mise.lock holds a checksum per platform.
-# Install: `mise install`, then `just install`. Python is uv's (backend/.python-version); just is pinned here (ADR 0023, amended: the Python stack lives in backend/).
-# Bump a pin by commit: edit the version, run `mise lock`, commit both files.
+# Dev tools, pinned exactly. Install: `just tools`. The justfile reads these pins.
+# Dependencies are declared in pyproject.toml and locked in uv.lock; shelf packages come by immutable git tag.
+# No vendoring; the plugin starts through launch.sh and needs uv and git on the machine.
 [tools]
+just = "1.58.0"
 uv = "0.13.0"
-just = "1.58.0"
-prek = "0.5.5"
+ruff = "0.17.2"
+"pipx:pyrefly" = "1.4.0"
+"pipx:import-linter" = "2.15"
+
+node = "24.15.0"
+pnpm = "10.32.1"
+prek = "0.6.1"
 gitleaks = "8.30.1"
-actionlint = "1.7.12"
-shellcheck = "0.11.0"
-hadolint = "2.15.1"
-"aqua:reteps/dockerfmt" = "0.5.4"
-# dclint is an npm package; node runs it (pinned here, so the repo does not lean on a node from elsewhere).
-node = "24.21.0"
-pnpm = "10.32.1"
-"npm:dclint" = "3.1.0"
-# compose.yml: yamlfmt formats it, Compose's own binary checks its schema and resolves its images
-# (`config`, no daemon needed), codespell spells its comments and names.
-yamlfmt = "0.21.0"
-docker-compose = "5.6.0"
-"github:gastownhall/beads" = { version = "1.3.1", bin = "bd" }
-# Agents search with rg and bulk-edit with ast-grep (docs/agents/editing.md); pinned, so none hunts for a binary on disk.
 ripgrep = "16.0.0"
 ast-grep = "0.51.3"
+"github:gastownhall/beads" = { version = "1.3.1", bin = "bd" }
+shfmt = "3.14.1"
+shellcheck = "0.11.0"
+bats = "1.14.0"
+"npm:@biomejs/biome" = "2.6.11"
+"npm:knip" = "6.55.0"
+"npm:dependency-cruiser" = "18.9.1"
+"npm:typescript" = "7.0.2"
+"npm:vite" = "8.4.2"
+"npm:vitest" = "5.1.2"
```

### `.config/mise.toml` — a2kay → shelf

Diff stat: 1 selected file/region changed, 10 insertions(+), 19 deletions(-).

```diff
--- a2kay/.config/mise.toml
+++ shelf/.config/mise.toml
@@ -1,24 +1,15 @@
-# Every tool a2kay runs, pinned exactly (the shelf's ADR 0024); mise.lock holds a checksum per platform.
-# Install: `mise install`, then `just install`. Python is uv's (backend/.python-version); just is pinned here (ADR 0023, amended: the Python stack lives in backend/).
+# Every tool that builds or tests the shelf, pinned exactly (ADR 0024); agent CLIs are never pinned; .config/mise.lock holds a checksum per platform.
+# Install: `just tools`. Python is uv's (.python-version); just is the rust-just dev dependency (ADR 0023).
 # Bump a pin by commit: edit the version, run `mise lock`, commit both files.
 [tools]
-uv = "0.13.0"
-just = "1.58.0"
-prek = "0.5.5"
+uv = "0.13.13"
+prek = "0.6.1"
+conftest = "0.71.1"
+shellcheck = "0.12.0"
 gitleaks = "8.30.1"
-actionlint = "1.7.12"
-shellcheck = "0.11.0"
-hadolint = "2.15.1"
-"aqua:reteps/dockerfmt" = "0.5.4"
-# dclint is an npm package; node runs it (pinned here, so the repo does not lean on a node from elsewhere).
-node = "24.21.0"
-pnpm = "10.32.1"
-"npm:dclint" = "3.1.0"
-# compose.yml: yamlfmt formats it, Compose's own binary checks its schema and resolves its images
-# (`config`, no daemon needed), codespell spells its comments and names.
-yamlfmt = "0.21.0"
-docker-compose = "5.6.0"
-"github:gastownhall/beads" = { version = "1.3.1", bin = "bd" }
-# Agents search with rg and bulk-edit with ast-grep (docs/agents/editing.md); pinned, so none hunts for a binary on disk.
+# Agents search with rg and bulk-edit with ast-grep (docs/agents/editing.md): pinned so none hunts for a binary on disk.
 ripgrep = "16.0.0"
 ast-grep = "0.51.3"
+"github:gastownhall/beads" = { version = "1.3.4", bin = "bd" }
+# any-stt reads and cuts audio with ffprobe and ffmpeg (conda-forge build pinned for linux only: it has no macOS arm64 lock entry, so `mise install --locked` failed there. On macOS the system ffmpeg is used, unpinned: `brew install ffmpeg`).
+"conda:ffmpeg" = { version = "8.0.1", os = ["linux"] }
```

### `.config/pre-commit-config.yaml` — a2kay → ogy

Diff stat: 1 selected file/region changed, 51 insertions(+), 51 deletions(-).

```diff
--- a2kay/.config/pre-commit-config.yaml
+++ ogy/.config/pre-commit-config.yaml
@@ -1,4 +1,5 @@
-# Git hooks, owned by prek (or pre-commit, which reads the same file). The blueprint recipe: bd never installs hooks itself
+# Git hooks, owned by prek (or pre-commit, which reads the same file). The blueprint recipe
+# (docs/research/blueprint-skill/research/hooks-and-beads.md): bd never installs hooks itself
 # (`bd init --skip-hooks`); its hooks run from here, first, so a failing check below still blocks the
 # commit and bd still runs. Install: `prek install` (installs every type in default_install_hook_types).
 default_install_hook_types: [pre-commit, post-merge, pre-push, post-checkout, prepare-commit-msg]
```

### `.config/pre-commit-config.yaml` — a2kay → delegate

Diff stat: 1 selected file/region changed, 45 insertions(+), 73 deletions(-).

```diff
--- a2kay/.config/pre-commit-config.yaml
+++ delegate/.config/pre-commit-config.yaml
@@ -1,6 +1,8 @@
-# Git hooks, owned by prek (or pre-commit, which reads the same file). The blueprint recipe: bd never installs hooks itself
+# Git hooks, owned by prek (or pre-commit, which reads the same file). The blueprint recipe
+# (docs/research/blueprint-skill/research/hooks-and-beads.md): bd never installs hooks itself
 # (`bd init --skip-hooks`); its hooks run from here, first, so a failing check below still blocks the
-# commit and bd still runs. Install: `prek install` (installs every type in default_install_hook_types).
+# commit and bd still runs. Install: `prek install -c .config/pre-commit-config.yaml` (installs every type in default_install_hook_types;
+# prek finds no config in .config/ by itself, so -c bakes `--config=` into every shim). A config kept at the root: plain `prek install`.
 default_install_hook_types: [pre-commit, post-merge, pre-push, post-checkout, prepare-commit-msg]
 repos:
 - repo: local
```

### `.config/pre-commit-config.yaml` — a2kay → shelf

Diff stat: 1 selected file/region changed, 23 insertions(+), 74 deletions(-).

```diff
--- a2kay/.config/pre-commit-config.yaml
+++ shelf/.config/pre-commit-config.yaml
@@ -1,4 +1,5 @@
-# Git hooks, owned by prek (or pre-commit, which reads the same file). The blueprint recipe: bd never installs hooks itself
+# Git hooks, owned by prek (or pre-commit, which reads the same file). The blueprint recipe
+# (docs/research/blueprint-skill/research/hooks-and-beads.md): bd never installs hooks itself
 # (`bd init --skip-hooks`); its hooks run from here, first, so a failing check below still blocks the
 # commit and bd still runs. Install: `prek install` (installs every type in default_install_hook_types).
 default_install_hook_types: [pre-commit, post-merge, pre-push, post-checkout, prepare-commit-msg]
```

### `.editorconfig` — ogy → delegate

Diff stat: 1 selected file/region changed, 2 insertions(+), 2 deletions(-).

```diff
--- ogy/.editorconfig
+++ delegate/.editorconfig
@@ -2,5 +2,5 @@
 
 [*.sh]
 indent_style = space
-indent_size = 2
-switch_case_indent = true
+indent_size = 4
+switch_case_indent = false
```

### `.gitignore` — a2kay → ogy

Diff stat: 1 selected file/region changed, 10 insertions(+), 48 deletions(-).

```diff
--- a2kay/.gitignore
+++ ogy/.gitignore
@@ -1,58 +1,20 @@
+.venv/
 __pycache__/
-*.py[cod]
-*.egg-info/
-.venv/
-.uv/
+*.pyc
 dist/
-build/
-.coverage
-.coverage.*
-htmlcov/
-.pytest_cache/
-.ruff_cache/
-.cache/
-.ty_cache/
-*.duckdb
-*.duckdb.wal
-.DS_Store
-.env
-.envrc
 
 # Beads / Dolt files (added by bd init)
 .dolt/
 *.db
 .beads-credential-key
 .beads/proxieddb/
+*.gate.lock*
 
-# Local working files, never part of the repo. `scratchpad/` is a spike directory;
-# `.fixtures/` held a writable copy of a real vault (the retired `just fixture-vault`); kept ignored so a copy can never be
-# committed — AGENTS.md §2, no real data in the repo).
-scratchpad/
-.fixtures/
-.pyrefly_cache/
-
-# `just eval` output (`.eval/<name>/`); the baseline worth keeping is `evals/<name>/baseline.*`.
-.eval/
-
-# Agent worktrees: one per agent, never committed (blueprint agents.worktrees)
+# bd hook files: prek owns the hooks (blueprint recipe)
+.beads/hooks/
+.claude/worktrees/
 .worktrees/
-.claude/worktrees/
-
-# bd 1.3.1 writes its gate lock at the repo root (shelf-b5f).
-.beads.gate.lock*
-
-# The UI project's installed node tooling (frontend/package.json); `just install` runs pnpm install there.
-node_modules/
-frontend/coverage/
-coverage/
-# The lock folder of the ui-install recipe (a killed run can leave it).
-frontend/.node-install.lock/
-
-# The UI's committed Vite build is the one dist/ that is tracked (ADR 0098).
-!frontend/dist/
-
-# `just build`: the committed frontend build (frontend/dist/) copied for the wheel (tools/build_static.py).
-backend/src/a2kay/ui/
-
-# `just a11y` output (frontend/test-results/): the axe report, its screenshots and Playwright's run folder.
-frontend/test-results/
+.cache/
+.ogy-report.xml
+docs/design/board/labs/lab30/qa/results/last.json
+ui/node_modules/
```

### `.gitignore` — a2kay → delegate

Diff stat: 1 selected file/region changed, 15 insertions(+), 45 deletions(-).

```diff
--- a2kay/.gitignore
+++ delegate/.gitignore
@@ -1,58 +1,28 @@
 __pycache__/
-*.py[cod]
-*.egg-info/
-.venv/
-.uv/
-dist/
-build/
-.coverage
-.coverage.*
-htmlcov/
-.pytest_cache/
-.ruff_cache/
-.cache/
-.ty_cache/
-*.duckdb
-*.duckdb.wal
+*.pyc
+*.bak*
 .DS_Store
-.env
-.envrc
 
 # Beads / Dolt files (added by bd init)
 .dolt/
 *.db
 .beads-credential-key
 .beads/proxieddb/
-
-# Local working files, never part of the repo. `scratchpad/` is a spike directory;
-# `.fixtures/` held a writable copy of a real vault (the retired `just fixture-vault`); kept ignored so a copy can never be
-# committed — AGENTS.md §2, no real data in the repo).
-scratchpad/
-.fixtures/
-.pyrefly_cache/
-
-# `just eval` output (`.eval/<name>/`); the baseline worth keeping is `evals/<name>/baseline.*`.
-.eval/
-
-# Agent worktrees: one per agent, never committed (blueprint agents.worktrees)
+*.gate.lock*
+.mise/*
+!.mise/locks/
 .worktrees/
+console/node_modules/
 .claude/worktrees/
 
-# bd 1.3.1 writes its gate lock at the repo root (shelf-b5f).
-.beads.gate.lock*
+# Local checker state and Python environment.
+.cache/
+.venv/
+.pytest_cache/
 
-# The UI project's installed node tooling (frontend/package.json); `just install` runs pnpm install there.
-node_modules/
-frontend/coverage/
-coverage/
-# The lock folder of the ui-install recipe (a killed run can leave it).
-frontend/.node-install.lock/
+# Generated console test coverage.
+console/coverage/
 
-# The UI's committed Vite build is the one dist/ that is tracked (ADR 0098).
-!frontend/dist/
-
-# `just build`: the committed frontend build (frontend/dist/) copied for the wheel (tools/build_static.py).
-backend/src/a2kay/ui/
-
-# `just a11y` output (frontend/test-results/): the axe report, its screenshots and Playwright's run folder.
-frontend/test-results/
+# Installed hooks and local Blueprint survey are not source artifacts.
+.beads/hooks/
+docs/blueprint/survey.md
```

### `.gitignore` — a2kay → shelf

Diff stat: 1 selected file/region changed, 19 insertions(+), 45 deletions(-).

```diff
--- a2kay/.gitignore
+++ shelf/.gitignore
@@ -1,22 +1,19 @@
+.venv/
 __pycache__/
-*.py[cod]
-*.egg-info/
-.venv/
-.uv/
+*.pyc
+.pytest_cache/
+.ruff_cache/
+.coverage
 dist/
 build/
-.coverage
-.coverage.*
-htmlcov/
-.pytest_cache/
-.ruff_cache/
-.cache/
-.ty_cache/
-*.duckdb
-*.duckdb.wal
-.DS_Store
-.env
-.envrc
+*.egg-info/
+uv.lock.*
+
+# Agent config: track shared commands/skills; ignore personal/local state.
+.claude/settings.local.json
+.claude/**/*.local.*
+.codex/settings.local.json
+.codex/**/*.local.*
 
 # Beads / Dolt files (added by bd init)
 .dolt/
```

### `AGENTS.md [blueprint block]` — a2kay → ogy

Diff stat: 1 selected file/region changed, 1 insertions(+), 1 deletions(-).

```diff
--- a2kay/AGENTS.md
+++ ogy/AGENTS.md
@@ -18,7 +18,7 @@
 | [docs/agents/domain.md](docs/agents/domain.md) | before naming a concept or recording a decision; index: `docs/adr/INDEX.md` |
 | [docs/agents/writing-for-agents.md](docs/agents/writing-for-agents.md) | before writing text an agent reads: AGENTS.md, docs/agents, a skill, a prompt, a helper's brief |
 | [docs/agents/python.md](docs/agents/python.md) | before writing or changing python code |
-| [docs/agents/compose.md](docs/agents/compose.md) | before writing or changing compose code |
+| [docs/agents/shell.md](docs/agents/shell.md) | before writing or changing shell code |
 | [docs/agents/mcp.md](docs/agents/mcp.md) | before writing or changing mcp code |
 
 Run `/blueprint` to audit this repo's setup; it changes nothing until the owner says yes.
```

### `AGENTS.md [blueprint block]` — a2kay → shelf

Diff stat: 1 selected file/region changed, 0 insertions(+), 2 deletions(-).

```diff
--- a2kay/AGENTS.md
+++ shelf/AGENTS.md
@@ -18,8 +18,6 @@
 | [docs/agents/domain.md](docs/agents/domain.md) | before naming a concept or recording a decision; index: `docs/adr/INDEX.md` |
 | [docs/agents/writing-for-agents.md](docs/agents/writing-for-agents.md) | before writing text an agent reads: AGENTS.md, docs/agents, a skill, a prompt, a helper's brief |
 | [docs/agents/python.md](docs/agents/python.md) | before writing or changing python code |
-| [docs/agents/compose.md](docs/agents/compose.md) | before writing or changing compose code |
-| [docs/agents/mcp.md](docs/agents/mcp.md) | before writing or changing mcp code |
 
 Run `/blueprint` to audit this repo's setup; it changes nothing until the owner says yes.
 <!-- blueprint:end -->
```

### `blueprint.toml [state]` — a2kay → ogy

Diff stat: 1 selected file/region changed, 31 insertions(+), 114 deletions(-).

```diff
--- a2kay/.config/blueprint.toml
+++ ogy/.config/blueprint.toml
@@ -1,126 +1,43 @@
-# Blueprint state for a2kay (the shelf's packages/blueprint README: the format). Human-owned.
+[[edge]]
+from = "python-uv"
+to = "node"
+via = "ui/tests/fixtures/tool-library.inspection.json"
+reason = "ogy serve ships the built ui/ (src/ogy/web/static/) and the ui tests read the documents the server sends; tests/test_ui_fixtures.py keeps them equal"
+[[module]]
+path = "ui"
+stack = "node"
+build = "src/ogy/web/static"
 
-[settings]
-# gate.clean-clone: a fresh clone's `just check`, flat on the host (no container since a2kay-sf3n),
-# passed in 153 s on the 8-core dev box while other sessions ran their suites (load ~19; ~125 s
-# when quiet), 2026-10-12. The budget keeps room for a busy shared box; past it, the row asks the
-# owner to raise the budget or speed the gate up.
-clean-clone-seconds = 228
-
-# The two shell scripts are macOS-only tools the owner runs by hand: build_app.sh builds the
-# launcher a2kay.app (codesign, hdiutil, plutil), mac-update.sh restarts the LaunchAgent
-# (launchctl). Nothing in the gate can run either, so the shell stack (shfmt, bats, hooks,
-# docs/agents/shell.md) would check nothing. Owner's decision, 2026-10-12.
-[[override]]
-id = "detection"
-scope = "packaging/macos/build_app.sh"
-reason = "macOS-only tool the owner runs by hand; nothing in the gate can execute it"
-decided_by = "owner"
-expires = 2027-04-12
-
-[[override]]
-id = "detection"
-scope = "tools/owner_install/update.sh"
-reason = "macOS-only tool the owner runs by hand; nothing in the gate can execute it"
-decided_by = "owner"
-expires = 2027-04-12
-
-# What a2kay is, judged from the engine's low-confidence evidence (2026-10-12).
-[[profile.classified]]
-claim = "mcp-server"
-decided_by = "agent"
-reason = "a FastMCP server; MCP is its main surface"
-
-[[profile.classified]]
-claim = "http-server"
-decided_by = "agent"
-reason = "`a2kay serve --transport http` is the shared server the daemon runs"
-
-[[profile.classified]]
-claim = "stores-data"
-decided_by = "agent"
-reason = "writes the markdown vault plus sqlite/duckdb sidecars (graph, search, run history, audit)"
-
-[[profile.classified]]
-claim = "llm-backed"
-decided_by = "agent"
-reason = "jobs call models through any-llm/anyembed and embeddings back hybrid search; optional, the core runs without a model"
-
-# onnxruntime (search) ships wheels for Python 3.11 to 3.14 only, so an uncapped range made
-# `uv tool install` on the Mac pick CPython 3.15 and fail to resolve. The cap goes when onnxruntime
-# publishes 3.15 wheels. Owner's yes, 2026-10-29.
-[[override]]
-id = "stack.python-uv.python-range"
-code = "not-supported"
-reason = "onnxruntime has no wheel for CPython 3.15; uv tool install picked 3.15 and failed to resolve"
-decided_by = "owner"
-expires = 2027-01-29
-
-# The one contract the two stacks meet at (ADR 0093): the committed JSON schema, one real reply per call and the shipped kind names,
-# built from the backend's wire models by tools/contract/contract.py. The UI's tests (node) read the samples; the backend's tests (python-uv)
-# validate against the schema. Neither stack imports the other.
-[[edge]]
-from = "node"
-to = "python-uv"
-via = "contract/schema.json"
-reason = "the wire contract the UI reads and the backend produces (contract/, ADR 0093)"
-
-# gate.no-ci: the one hosted workflow builds, publishes and deploys the image on every push to main
-# (ADR 0094). It runs no check: the gate stays local (ADR 0079). Owner's decision, 2026-11-28.
-[[override]]
-id = "gate.no-ci"
-scope = ".github/workflows/image.yml"
-reason = "image build and homelab deploy on every push to main (ADR 0094); no check runs in it"
-decided_by = "owner"
-expires = 2027-05-28
-
-# The UI is a node folder below the root: blueprint renders it as the just module `frontend` (`frontend::lint`, ...). It is a React app
-# built by Vite (ADR 0098); the build is committed in `frontend/dist/` and `frontend::build-check` fails when it is stale.
-[[module]]
-path = "frontend"
-stack = "node"
-build = "frontend/dist"
-
-# The Python stack (ADR 0034). The MCP server is built through the shelf's mcp-bridge
-# (`fastmcp_server_from_components`), never a literal `FastMCP(` call, so blueprint's detection misses it:
-# declared here so docs/agents/mcp.md stays linked.
-[[module]]
-path = "backend"
-stack = "python"
-frameworks = ["mcp"]
-
-[profile.frameworks]
-mcp = "backend"
-
-# The values docs/agents/*.md is rendered with (`blueprint gate render`; never edit those files).
-# a2kay's own additions to them live in AGENTS.md, "Repo additions to docs/agents".
 [agents]
 toolchain_tool = "uv"
-toolchain_run = "`uv sync` (from `backend/`; `just install` on a fresh clone)"
+toolchain_run = "`uv sync`"
 formatter_tool = "ruff format"
-formatter_run = "`just check` (`lint-changed`)"
+formatter_run = "`uv run ruff format .`"
 linter_tool = "ruff check"
-linter_run = "`just check` (`lint-changed`); `just lint` over everything"
-types_tool = "pyrefly (preset `strict`)"
-types_run = "`just typecheck`"
+linter_run = "`uv run ruff check .`"
+types_tool = "pyrefly"
+types_run = "`uv run pyrefly check`"
 spelling_tool = "codespell"
-spelling_run = "`just check` (`lint-changed`)"
-dependencies_tool = "deptry, `uv lock --check`"
+spelling_run = "`uv run codespell`"
+dependencies_tool = "deptry"
 dependencies_run = "`just deps`"
-tests_tool = "pytest through gate-runner, one unit per domain"
+tests_tool = "pytest through gate-runner"
 tests_run = "`just test`"
-coverage_tool = "none"
-coverage_run = "no floor declared: a skipped unit passed on the same input (AGENTS.md §1)"
+coverage_tool = "pytest-cov, floor 65"
+coverage_run = "`just check-all`"
 architecture_tool = "import-linter"
 architecture_run = "`just arch`"
 hooks_tool = "prek"
 hooks_run = "`.config/pre-commit-config.yaml`"
-inner_loop = "uv run pytest -n auto -m \"not slow\" tests/usecases   # from backend/: the scenarios, no gate"
-scenario_dir = "backend/tests/usecases/"
-unit_dir = "backend/tests/"
-architecture_dir = "backend/pyproject.toml [tool.importlinter], guarded by backend/tests/test_layer_contract.py"
-layer_config = "backend/pyproject.toml [tool.importlinter]"
-glossary_file = "CONTEXT.md"
-hot_files = "backend/src/a2kay/app.py, backend/src/a2kay/serve.py, backend/pyproject.toml"
-core = "backend/src/a2kay/core/"
-mcp_root = "backend/"
+inner_loop = "`uv run pytest path::name` (one test while iterating); `just ogy check` (the knowledge base, from this checkout)"
+scenario_dir = "`tests/` (pytest functions or classes; end-to-end ones drive `ogy.cli.run` on a throwaway repository from `tests/conftest.py`)"
+unit_dir = "`tests/test_<module>.py`, one file per source module"
+architecture_dir = "`[tool.importlinter]` in `pyproject.toml`, run by `just arch`"
+layer_config = "`[tool.importlinter]` in `pyproject.toml`"
+glossary_file = "the knowledge base glossary (`just ogy glossary`, `docs/kb/**/glossary.yml`)"
+hot_files = "`src/ogy/cli.py`, `pyproject.toml`"
+core = "`src/ogy/`"
+mcp_root = "`.`"
+
+[settings]
+clean-clone-seconds = 1204
```

### `blueprint.toml [state]` — a2kay → delegate

Diff stat: 1 selected file/region changed, 67 insertions(+), 104 deletions(-).

```diff
--- a2kay/.config/blueprint.toml
+++ delegate/docs/blueprint/blueprint.toml
@@ -1,126 +1,89 @@
-# Blueprint state for a2kay (the shelf's packages/blueprint README: the format). Human-owned.
+# Phase 2 remediation: owner decisions recorded 2026-12-12.
+# Delegate 0.78.0, db6063f; shelf origin/main 8780a9dde, blueprint 0.43.5.
+# Keep stacks/frameworks detected: python-uv at ., node/Vite at console/, shell launch.sh.
+# Do not declare framework mcp: its FastMCP/verbs profile does not fit this custom server.
+# Owner rejected deployed, ships-image, holds-secrets and scheduled-jobs below.
 
-[settings]
-# gate.clean-clone: a fresh clone's `just check`, flat on the host (no container since a2kay-sf3n),
-# passed in 153 s on the 8-core dev box while other sessions ran their suites (load ~19; ~125 s
-# when quiet), 2026-10-12. The budget keeps room for a busy shared box; past it, the row asks the
-# owner to raise the budget or speed the gate up.
-clean-clone-seconds = 228
+[[profile.classified]]
+claim = "application"
+where = "README.md:3"
+decided_by = "agent"
+reason = "Runs detached worker sessions with a Python backend and a React console; distributed as a Claude plugin, not a library."
 
-# The two shell scripts are macOS-only tools the owner runs by hand: build_app.sh builds the
-# launcher a2kay.app (codesign, hdiutil, plutil), mac-update.sh restarts the LaunchAgent
-# (launchctl). Nothing in the gate can run either, so the shell stack (shfmt, bats, hooks,
-# docs/agents/shell.md) would check nothing. Owner's decision, 2026-10-12.
-[[override]]
-id = "detection"
-scope = "packaging/macos/build_app.sh"
-reason = "macOS-only tool the owner runs by hand; nothing in the gate can execute it"
-decided_by = "owner"
-expires = 2027-04-12
-
-[[override]]
-id = "detection"
-scope = "tools/owner_install/update.sh"
-reason = "macOS-only tool the owner runs by hand; nothing in the gate can execute it"
-decided_by = "owner"
-expires = 2027-04-12
-
-# What a2kay is, judged from the engine's low-confidence evidence (2026-10-12).
 [[profile.classified]]
 claim = "mcp-server"
+where = "src/delegate/server.py:253"
 decided_by = "agent"
-reason = "a FastMCP server; MCP is its main surface"
+reason = "Custom newline-delimited stdio JSON-RPC server handles MCP initialize, tools/list and tools/call; launch.sh is the plugin entrypoint. This is a surface claim, not FastMCP framework adoption."
 
 [[profile.classified]]
 claim = "http-server"
+where = "src/delegate/web.py:31"
 decided_by = "agent"
-reason = "`a2kay serve --transport http` is the shared server the daemon runs"
+reason = "Python ThreadingHTTPServer binds loopback, serves the JSON API and statically built console/dist."
+
+[[profile.classified]]
+claim = "web-ui"
+where = "console/package.json"
+decided_by = "agent"
+reason = "React/TypeScript console built with Vite and tested with Vitest is frontend application code; node-tooling does not fit."
+
+[[profile.classified]]
+claim = "cli"
+where = "src/delegate/__main__.py:54"
+decided_by = "agent"
+reason = "Argparse exposes sessions, stop and wait through python -m delegate, in addition to the stdio MCP entrypoint."
 
 [[profile.classified]]
 claim = "stores-data"
+where = "docs/dev/integrations.md:56"
 decided_by = "agent"
-reason = "writes the markdown vault plus sqlite/duckdb sidecars (graph, search, run history, audit)"
+reason = "The durable local registry persists sessions, attempt results, activity and completion markers under the application data directory."
 
 [[profile.classified]]
 claim = "llm-backed"
+where = "docs/dev/integrations.md:9"
 decided_by = "agent"
-reason = "jobs call models through any-llm/anyembed and embeddings back hybrid search; optional, the core runs without a model"
+reason = "Role routing launches installed model harnesses through any-agent with readiness checks and model fallback."
 
-# onnxruntime (search) ships wheels for Python 3.11 to 3.14 only, so an uncapped range made
-# `uv tool install` on the Mac pick CPython 3.15 and fail to resolve. The cap goes when onnxruntime
-# publishes 3.15 wheels. Owner's yes, 2026-10-29.
+[[profile.rejected]]
+claim = "deployed"
+where = "owner:2026-12-12"
+decided_by = "owner"
+reason = "no"
+
+[[profile.rejected]]
+claim = "ships-image"
+where = "owner:2026-12-12"
+decided_by = "owner"
+reason = "no"
+
+[[profile.rejected]]
+claim = "holds-secrets"
+where = "owner:2026-12-12"
+decided_by = "owner"
+reason = "no"
+
+[[profile.rejected]]
+claim = "scheduled-jobs"
+where = "owner:2026-12-12"
+decided_by = "owner"
+reason = "no"
+
 [[override]]
-id = "stack.python-uv.python-range"
-code = "not-supported"
-reason = "onnxruntime has no wheel for CPython 3.15; uv tool install picked 3.15 and failed to resolve"
+id = "layout.stacks-in-own-folders"
+reason = "path rewrite of launcher, packaging, tests deferred to its own change"
 decided_by = "owner"
-expires = 2027-01-29
+expires = 2027-02-01
 
-# The one contract the two stacks meet at (ADR 0093): the committed JSON schema, one real reply per call and the shipped kind names,
-# built from the backend's wire models by tools/contract/contract.py. The UI's tests (node) read the samples; the backend's tests (python-uv)
-# validate against the schema. Neither stack imports the other.
+[[module]]
+path = "console"
+stack = "node"
+frameworks = ["vite"]
+build = "console/dist"
+
 [[edge]]
-from = "node"
-to = "python-uv"
-via = "contract/schema.json"
-reason = "the wire contract the UI reads and the backend produces (contract/, ADR 0093)"
-
-# gate.no-ci: the one hosted workflow builds, publishes and deploys the image on every push to main
-# (ADR 0094). It runs no check: the gate stays local (ADR 0079). Owner's decision, 2026-11-28.
-[[override]]
-id = "gate.no-ci"
-scope = ".github/workflows/image.yml"
-reason = "image build and homelab deploy on every push to main (ADR 0094); no check runs in it"
-decided_by = "owner"
-expires = 2027-05-28
-
-# The UI is a node folder below the root: blueprint renders it as the just module `frontend` (`frontend::lint`, ...). It is a React app
-# built by Vite (ADR 0098); the build is committed in `frontend/dist/` and `frontend::build-check` fails when it is stale.
-[[module]]
-path = "frontend"
-stack = "node"
-build = "frontend/dist"
-
-# The Python stack (ADR 0034). The MCP server is built through the shelf's mcp-bridge
-# (`fastmcp_server_from_components`), never a literal `FastMCP(` call, so blueprint's detection misses it:
-# declared here so docs/agents/mcp.md stays linked.
-[[module]]
-path = "backend"
-stack = "python"
-frameworks = ["mcp"]
-
-[profile.frameworks]
-mcp = "backend"
-
-# The values docs/agents/*.md is rendered with (`blueprint gate render`; never edit those files).
-# a2kay's own additions to them live in AGENTS.md, "Repo additions to docs/agents".
-[agents]
-toolchain_tool = "uv"
-toolchain_run = "`uv sync` (from `backend/`; `just install` on a fresh clone)"
-formatter_tool = "ruff format"
-formatter_run = "`just check` (`lint-changed`)"
-linter_tool = "ruff check"
-linter_run = "`just check` (`lint-changed`); `just lint` over everything"
-types_tool = "pyrefly (preset `strict`)"
-types_run = "`just typecheck`"
-spelling_tool = "codespell"
-spelling_run = "`just check` (`lint-changed`)"
-dependencies_tool = "deptry, `uv lock --check`"
-dependencies_run = "`just deps`"
-tests_tool = "pytest through gate-runner, one unit per domain"
-tests_run = "`just test`"
-coverage_tool = "none"
-coverage_run = "no floor declared: a skipped unit passed on the same input (AGENTS.md §1)"
-architecture_tool = "import-linter"
-architecture_run = "`just arch`"
-hooks_tool = "prek"
-hooks_run = "`.config/pre-commit-config.yaml`"
-inner_loop = "uv run pytest -n auto -m \"not slow\" tests/usecases   # from backend/: the scenarios, no gate"
-scenario_dir = "backend/tests/usecases/"
-unit_dir = "backend/tests/"
-architecture_dir = "backend/pyproject.toml [tool.importlinter], guarded by backend/tests/test_layer_contract.py"
-layer_config = "backend/pyproject.toml [tool.importlinter]"
-glossary_file = "CONTEXT.md"
-hot_files = "backend/src/a2kay/app.py, backend/src/a2kay/serve.py, backend/pyproject.toml"
-core = "backend/src/a2kay/core/"
-mcp_root = "backend/"
+from = "python-uv"
+to = "node"
+via = "docs/dev/console-api.md"
+reason = "The Python loopback JSON API is the React console contract; web.py serves the committed console/dist artifact."
```

### `blueprint.toml [state]` — a2kay → shelf

Diff stat: 1 selected file/region changed, 30 insertions(+), 119 deletions(-).

```diff
--- a2kay/.config/blueprint.toml
+++ shelf/docs/blueprint/blueprint.toml
@@ -1,126 +1,37 @@
-# Blueprint state for a2kay (the shelf's packages/blueprint README: the format). Human-owned.
+# Blueprint state for the shelf (packages/blueprint README: the format). Human-owned.
 
 [settings]
-# gate.clean-clone: a fresh clone's `just check`, flat on the host (no container since a2kay-sf3n),
-# passed in 153 s on the 8-core dev box while other sessions ran their suites (load ~19; ~125 s
-# when quiet), 2026-10-12. The budget keeps room for a busy shared box; past it, the row asks the
-# owner to raise the budget or speed the gate up.
-clean-clone-seconds = 228
+# gate.clean-clone: a fresh clone's `just check`, measured at 19 s with the gate image cached
+# (2026-10-10); an image rebuild after a lockfile change takes about 1-2 min more.
+clean-clone-seconds = 240
 
-# The two shell scripts are macOS-only tools the owner runs by hand: build_app.sh builds the
-# launcher a2kay.app (codesign, hdiutil, plutil), mac-update.sh restarts the LaunchAgent
-# (launchctl). Nothing in the gate can run either, so the shell stack (shfmt, bats, hooks,
-# docs/agents/shell.md) would check nothing. Owner's decision, 2026-10-12.
-[[override]]
-id = "detection"
-scope = "packaging/macos/build_app.sh"
-reason = "macOS-only tool the owner runs by hand; nothing in the gate can execute it"
-decided_by = "owner"
-expires = 2027-04-12
-
-[[override]]
-id = "detection"
-scope = "tools/owner_install/update.sh"
-reason = "macOS-only tool the owner runs by hand; nothing in the gate can execute it"
-decided_by = "owner"
-expires = 2027-04-12
-
-# What a2kay is, judged from the engine's low-confidence evidence (2026-10-12).
-[[profile.classified]]
-claim = "mcp-server"
-decided_by = "agent"
-reason = "a FastMCP server; MCP is its main surface"
-
-[[profile.classified]]
-claim = "http-server"
-decided_by = "agent"
-reason = "`a2kay serve --transport http` is the shared server the daemon runs"
-
-[[profile.classified]]
-claim = "stores-data"
-decided_by = "agent"
-reason = "writes the markdown vault plus sqlite/duckdb sidecars (graph, search, run history, audit)"
-
-[[profile.classified]]
-claim = "llm-backed"
-decided_by = "agent"
-reason = "jobs call models through any-llm/anyembed and embeddings back hybrid search; optional, the core runs without a model"
-
-# onnxruntime (search) ships wheels for Python 3.11 to 3.14 only, so an uncapped range made
-# `uv tool install` on the Mac pick CPython 3.15 and fail to resolve. The cap goes when onnxruntime
-# publishes 3.15 wheels. Owner's yes, 2026-10-29.
-[[override]]
-id = "stack.python-uv.python-range"
-code = "not-supported"
-reason = "onnxruntime has no wheel for CPython 3.15; uv tool install picked 3.15 and failed to resolve"
-decided_by = "owner"
-expires = 2027-01-29
-
-# The one contract the two stacks meet at (ADR 0093): the committed JSON schema, one real reply per call and the shipped kind names,
-# built from the backend's wire models by tools/contract/contract.py. The UI's tests (node) read the samples; the backend's tests (python-uv)
-# validate against the schema. Neither stack imports the other.
-[[edge]]
-from = "node"
-to = "python-uv"
-via = "contract/schema.json"
-reason = "the wire contract the UI reads and the backend produces (contract/, ADR 0093)"
-
-# gate.no-ci: the one hosted workflow builds, publishes and deploys the image on every push to main
-# (ADR 0094). It runs no check: the gate stays local (ADR 0079). Owner's decision, 2026-11-28.
-[[override]]
-id = "gate.no-ci"
-scope = ".github/workflows/image.yml"
-reason = "image build and homelab deploy on every push to main (ADR 0094); no check runs in it"
-decided_by = "owner"
-expires = 2027-05-28
-
-# The UI is a node folder below the root: blueprint renders it as the just module `frontend` (`frontend::lint`, ...). It is a React app
-# built by Vite (ADR 0098); the build is committed in `frontend/dist/` and `frontend::build-check` fails when it is stale.
-[[module]]
-path = "frontend"
-stack = "node"
-build = "frontend/dist"
-
-# The Python stack (ADR 0034). The MCP server is built through the shelf's mcp-bridge
-# (`fastmcp_server_from_components`), never a literal `FastMCP(` call, so blueprint's detection misses it:
-# declared here so docs/agents/mcp.md stays linked.
-[[module]]
-path = "backend"
-stack = "python"
-frameworks = ["mcp"]
-
-[profile.frameworks]
-mcp = "backend"
-
-# The values docs/agents/*.md is rendered with (`blueprint gate render`; never edit those files).
-# a2kay's own additions to them live in AGENTS.md, "Repo additions to docs/agents".
+# Values for the {{name}} slots of the docs/agents templates (`blueprint gate render` fills them; shelf-m9xf.2).
 [agents]
-toolchain_tool = "uv"
-toolchain_run = "`uv sync` (from `backend/`; `just install` on a fresh clone)"
-formatter_tool = "ruff format"
-formatter_run = "`just check` (`lint-changed`)"
-linter_tool = "ruff check"
-linter_run = "`just check` (`lint-changed`); `just lint` over everything"
-types_tool = "pyrefly (preset `strict`)"
+scenario_dir = "packages/<name>/tests/features/"
+unit_dir = "packages/<name>/tests/"
+architecture_dir = "tests/"
+layer_config = "[tool.importlinter] in pyproject.toml; the tools/ layer: tools/arch_rules/arch_rules.py"
+hot_files = "uv.lock, .config/mise.lock, the generated catalog indexes"
+core = "packages/*/src contracts and catalog/"
+glossary_file = "CONTEXT.md"
+inner_loop = "just test                # the tests the change reaches"
+toolchain_tool = "uv, committed `uv.lock`, declared Python range or `.python-version`"
+toolchain_run = "`uv sync`"
+formatter_tool = "`ruff format`"
+formatter_run = "`just format` (check in the gate)"
+linter_tool = "`ruff check`, the shelf's rule set from `[tool.ruff.lint]`"
+linter_run = "`just lint`"
+types_tool = 'pyrefly, `preset = "strict"`'
 types_run = "`just typecheck`"
 spelling_tool = "codespell"
-spelling_run = "`just check` (`lint-changed`)"
-dependencies_tool = "deptry, `uv lock --check`"
+spelling_run = "`just spell`"
+dependencies_tool = "deptry (unused, missing, transitive)"
 dependencies_run = "`just deps`"
-tests_tool = "pytest through gate-runner, one unit per domain"
-tests_run = "`just test`"
-coverage_tool = "none"
-coverage_run = "no floor declared: a skipped unit passed on the same input (AGENTS.md §1)"
-architecture_tool = "import-linter"
-architecture_run = "`just arch`"
-hooks_tool = "prek"
-hooks_run = "`.config/pre-commit-config.yaml`"
-inner_loop = "uv run pytest -n auto -m \"not slow\" tests/usecases   # from backend/: the scenarios, no gate"
-scenario_dir = "backend/tests/usecases/"
-unit_dir = "backend/tests/"
-architecture_dir = "backend/pyproject.toml [tool.importlinter], guarded by backend/tests/test_layer_contract.py"
-layer_config = "backend/pyproject.toml [tool.importlinter]"
-glossary_file = "CONTEXT.md"
-hot_files = "backend/src/a2kay/app.py, backend/src/a2kay/serve.py, backend/pyproject.toml"
-core = "backend/src/a2kay/core/"
-mcp_root = "backend/"
+tests_tool = "pytest, strict markers, xdist"
+tests_run = "`just test` (the tests the change reaches; `just test-all` runs every one)"
+coverage_tool = "pytest-cov with a floor just below current"
+coverage_run = "in `just test`"
+architecture_tool = "import-linter contracts in `[tool.importlinter]`; ruff TID251 banned-api for banned APIs"
+architecture_run = "`just arch` (banned APIs ride `just lint`); see [architecture.md](architecture.md)"
+hooks_tool = "prek: ruff check and ruff format on staged `.py`"
+hooks_run = "[gate.md](gate.md)"
```

### `docs/adr/INDEX.md` — a2kay → shelf

Diff stat: 1 selected file/region changed, 49 insertions(+), 107 deletions(-).

```diff
--- a2kay/docs/adr/INDEX.md
+++ shelf/docs/adr/INDEX.md
@@ -1,130 +1,72 @@
 # Decisions
 
-Generated by `uv run blueprint gate render`; never edit by hand. Each line is a decision in force.
+Generated by `python -m any_knowledge index --write`; never edit by hand. Each line is a decision in force.
 This index is what you need to work. Open an ADR file only to challenge or change its decision:
 the file holds the reasons, the rejected options and the history.
 
-## attachments
+## agents
 
-- [0033](0033-rent-leaf-converters-own-projection.md) **Rent leaf converters; A2K owns projection orchestration**: Attachments are never converted in-process; A2K schedules projection into the sandboxed job runtime (per attachment since ADR 0054), renting leaf converters (docling, pandoc, whisper and others).
-- [0041](0041-attachments-in-git-through-lfs.md) **Attachments are committed; binaries through git LFS**: Every attachment is committed with its entity: text-named files as git content, all others through git LFS by static path patterns; a binary write is refused without LFS; names are NFC.
-- [0054](0054-projection-per-attachment-call-body-is-the-minutes.md) **Every convertible attachment gets its own Markdown projection; a call's body is its minutes**: Each convertible attachment, on any kind, gets a committed, indexed {name}.md projection beside it; a body is never a projection; a call's body is our minutes, its transcript an attachment.
-- [0096](0096-raw-agent-transcripts-live-in-object-storage-not-git-lfs.md) **Raw agent transcripts live in object storage, not in git or LFS**: The raw archive of agent sessions is kept as hash-named objects in an S3-compatible bucket, outside the vault and outside git LFS; the vault holds only the readable conversation and a record with a locator. An exception to ADR 0041's rule that attachments are committed.
+- [0019](0019-one-agent-per-worktree.md) **One agent per git worktree**: Every agent session works in its own worktree and branch; worktree folders are git-ignored; no worktree stays more than a day out of step with main, either way.
 
-## history
+## doctrine
 
-- [0040](0040-server-owned-history.md) **The server owns the vault's history**: The server owns history: every write is one commit of exactly its paths, it syncs with the remote, a delete is a commit, a merge conflict locks the knowledge base, and git is not an agent tool.
+- [0002](0002-doctrine-homes-in-the-shelf.md) **Doctrine homes in the shelf**: The shelf is the single self-contained home of its own operating model; consumers only point to it, and no external knowledge base is needed to use it. Amended 2026-11-28 (ADR 0027): no CI.
+- [0003](0003-ontology-lives-as-flat-files.md) **The ontology lives as flat files**: The shelf's catalog, use-cases and ledger are plain files under version control, one per instance, with every rollup derived; they are never a2kay EntityTypes.
+- [0028](0028-hard-opinions.md) **The shelf and everything built on it are hard opinionated**: No optionality, no backward compatibility in code, no redundancy; behaviour is decomposed behind owners, injected as instances, and checked against the shelf first. Constitution Articles II and III.
+- [0030](0030-tolerance-and-destructive-flags-are-debt.md) **Tolerance and destructive flags are debt, converted to exceptions and verbs**: force, missing_ok, ignore_errors, overwrite and kin are not a justified exception; the call raises a typed exception and the caller that tolerates it catches it.
 
-## job-runtime
+## gate
 
-- [0078](0078-model-jobs-reserve-each-daily-attempt-before-calling.md) **Model jobs reserve each daily attempt before calling**: Each job needs an explicit machine-local UTC-day completion-attempt limit; zero is the default, reservations precede provider calls, and failures and interrupted calls consume attempts.
-- [0080](0080-bundled-jobs-run-from-the-package-no-vault-holds-a-copy.md) **Bundled jobs run from the a2kay package; no vault holds a copy**: Bundled jobs run from the installed package with no vault copy and no trust grant; init and migrate copy no job; a vault's own jobs stay allowed, trusted per vault.
+- [0004](0004-linters-are-a-config-preset.md) **Linters are a config-preset, not a CLI**: The shelf's pyproject [tool.*] blocks are the lint reference; consumers copy and own them. Amended 2026-11-28: the engine runs the standard steps (`blueprint gate lint`); no other lint CLI.
+- [0005](0005-architecture-rules-are-native-fitness-tests.md) **Architecture rules run in the toolchain; AST facts are native tests**: Import-graph rules run in-toolchain (import-linter in pyproject; ruff TID251 for banned APIs); AST-fact rules stay pure-stdlib pytest, body duplication blocking across packages too; no policy engine.
+- [0018](0018-new-checkpoints-warn-until-the-next-audit.md) **A blueprint checkpoint is enforced from the pin; a waiver is the only way to wait**: The pinned blueprint tag decides which checkpoints judge a repo, so a new one fails after a pin bump; a repo waives one in its config with a reason and an expiry, and an expired waiver fails.
+- [0020](0020-prek-runs-every-hook.md) **prek runs every git hook, bd's included**: prek is the one hook manager; bd's events run from .pre-commit-config.yaml via `bd hooks run`; bd never installs hooks itself and core.hooksPath stays unset.
+- [0021](0021-affected-tests-stay-on-affected-py.md) **The gate core is the shelf's own, one adapter per stack; moon is rejected**: Affected selection, receipts and the run guard live in a shelf-owned core, one adapter per stack. Amended 2026-11-28: steps declare their inputs (ADR 0031); the engine owns the standard steps (0033).
+- [0022](0022-every-exception-is-justified.md) **Every exception to a blueprint rule is justified**: An override or ignored path in blueprint.toml needs a reason and either an expires date or an adr naming the accepted ADR that records the durable decision; the gate reports one without.
+- [0023](0023-the-gate-runner-is-just.md) **The gate runner is just**: Every repo's gate is a justfile run by a pinned `just` (rust-just at the root pyproject, else mise.toml); blueprint reads the gate graph from `just --dump --dump-format json`. A Makefile is not read.
+- [0027](0027-no-repository-has-ci.md) **No repository has GitHub Actions CI; the local gate is the gate**: No repository holds GitHub Actions configuration. Done is the local `just check` green on the tree pushed and on a merged tree; blueprint's `gate.no-ci` fails a repo with workflows.
+- [0029](0029-the-justfile-imports-blueprint-rendered-parts.md) **A repo's justfile imports blueprint-rendered parts; `import`, not `mod`**: The gate's common recipes are files `blueprint gate render` writes per stack; the repo's justfile imports them (`import`, not `mod`) and owns the rest; `render --check` is the drift check.
+- [0031](0031-gate-steps-declare-their-inputs.md) **Every gate step declares the files it reads; a step whose inputs did not change is not started**: gate-inputs.toml lists each step's input globs; gate-runner does not start a step none of whose inputs changed; blueprint checkpoints stay one step reading the whole repo.
+- [0033](0033-blueprint-owns-the-standard-gate-steps.md) **Blueprint owns the standard gate steps; a repo that differs declares it, and nothing it runs goes unchecked**: Test units, node-tooling, recipe shadowing and calls, docker build --check, and worktree scope: gaps a2kay and homelab found are fixed in blueprint, never by weakening a checkpoint or silent override.
+- [0034](0034-repo-layout.md) **Repo layout: one code base at the root, two in backend/ and frontend/**: One code base stays at the repo root; two live in backend/ and frontend/, the root holding repo-level files only; a workspace needs a second package; the stacks' contract is a committed file.
+- [0035](0035-tool-config-lives-in-dot-config.md) **Tool config lives in .config/, caches in .cache/, deploy files in deploy/**: Tool config leaves the repo root for .config/, caches for .cache/, deploy files for deploy/, unless the tool cannot, moving breaks it, or it is an IDE or ecosystem file.
+- [0036](0036-the-project-is-the-unit-config-and-logs-are-scoped-by.md) **The project (a folder with its own manifest) is the unit config and gate logs are scoped by**: A project is a folder with a manifest; waivers and overrides take an optional `project = "<folder>"`, the gate tags lines `project:step`, a run from a project folder judges only it.
 
-## mcp
+## knowledge
 
-- [0064](0064-a-set-is-swapped-by-replace-naming-it.md) **A set field is swapped whole by an update that names it in replace**: update(fields=…, replace=[set names]) swaps those set fields for their listed members; intro marks a set field with set=true; fields alone still refuses a set.
-- [0068](0068-the-first-intro-is-lean-and-routes-belong-to-kinds.md) **Intro is a deterministic catalog and focused overview**: One intro offers bounded discovery and explicit views; kinds arrays select read, write or their scoped union; connection carries no personal context.
-- [0085](0085-an-agent-reply-is-sent-once-and-its-row-lists-are-tsv.md) **An agent reply is sent once, and its row lists are TSV**: An agent reply is its text alone, and its row lists (find rows, read outlines) are one TSV string; the command line prints the same unless --json, and the owner API and spoke keep JSON objects.
+- [0017](0017-living-adrs-and-a-generated-index.md) **Decisions are living ADRs; agents read a generated index**: CONTEXT.md is the glossary; each decision topic is one docs/adr/NNNN-slug.md, rewritten when it changes with the old choice in its History; agents read only the generated docs/adr/INDEX.md.
+- [0039](0039-agent-texts-carry-rules-evidence-lives-in-adrs.md) **Text an agent reads carries rules only; the evidence behind them lives in ADRs**: AGENTS.md, docs/agents, skills and prompts state rules as commands and fragments, without history, dates or measurements; the evidence that earned a rule is kept in an ADR's History.
 
-## mcp-surface
+## packaging
 
-- [0070](0070-batch-update-and-delete.md) **Many updates or deletes are one update or delete call with items; each item its own result; one commit**: update and delete take items (up to 100), each its own ref, version and arguments; values beside items default every item; one commit; a bad or stale item refuses only itself.
-- [0071](0071-find-takes-queries.md) **Several questions are one find call with queries; each question its own result, ranked as a find of its own**: find takes queries (up to 10), each a find of its own; values beside it are defaults; each question gets its own page or refusal, in order, rows compact; a bad question refuses only itself.
-- [0074](0074-read-takes-refs.md) **Several reads are one read call with refs; each ref its own result, read as a single read of it**: read takes refs (up to 20), each a ref or an object with its own options; options beside refs are defaults, an item's own win; each ref has its own result, in order; a bad ref refuses only itself.
-- [0077](0077-sensitivity-is-a-vault-setting-off-by-default.md) **Sensitivity is a vault setting, off by default**: config.yml says sensitivity on or off; off (the default) admits every entity to every call and drops the sensitive argument and withheld counts from tools and replies; file marks stay.
+- [0001](0001-repo-topology.md) **Repo topology, one shared repo, git-tag versions**: One shared repo holds all packages as a uv workspace; versions are namespaced git tags, never deleted; apps stay separate repos and pin by tag.
+- [0008](0008-name-packages-for-the-deliverable.md) **Name packages for the deliverable**: Name a package for what it delivers, tested before the first tag; a tool package gets a descriptive name with no `any-` or `tool-` prefix and `kind = "tool"` in the catalog.
+- [0037](0037-fastmcp-is-the-registry-mcp-http-projects-it.md) **FastMCP is the verb registry; mcp-http projects it to HTTP**: A verb is a FastMCP tool; no neutral verbs core or per-surface bridges. One package, mcp-http, turns a built server into OpenAPI 3.1 and Starlette routes; a2effect carries http_status.
 
-## migration
+## skills
 
-- [0084](0084-a-migration-that-cannot-decide-asks-the-owner-and-finishes-from-the-answers.md) **A migration that cannot decide asks the owner and finishes from the answers**: A migration step that cannot decide returns questions, not a silent leftover; `a2kay migrate` prints them and exits 3, and `--answers FILE` finishes the run idempotently.
+- [0014](0014-skill-is-a-shelf-kind.md) **skill is a shelf Kind, distributed as a claude plugin**: Skills are a shelf Kind under the one shared loop, released by first-party claude plugin tooling from this repo; only push-based (auto-triggering) skills are catalogued.
 
-## node-model
+## stack
 
-- [0026](0026-everything-is-a-node-registered-kinds.md) **Everything is a node; all registered kinds (light↔heavy), no loose docs**: Every .md concept file is a node of a registered kind, heavy or light; there are no loose documents, and a new document type needs cheap kind registration.
-- [0027](0027-structure-follows-cardinality.md) **Structure follows cardinality; container-folders are not nodes; the human-legibility law**: The parent kind declares each child kind's cardinality (1 or n); that drives validation and foldering (card-n gets a folder); container folders are never nodes, under a human-legibility law.
-- [0028](0028-file-shape-per-kind-convert.md) **File shape is per-kind (leaf/container); `convert` changes kind; downgrade iff childless**: File shape (leaf or container) is a property of the kind; change it with the convert verb, which keeps the id, and allow container-to-leaf only when the container is childless.
-- [0030](0030-id-canonical-links-no-export.md) **id-canonical links (`[[kind/id|name]]`); no export; single encapsulated experience**: Links are stored as [[kind/id|name]], one id-canonical form with no path-link projection and no export; the resolver is exact-match and never auto-resolves ambiguity.
-- [0032](0032-folder-path-id-is-identity-numeric-canonical.md) **Identity is the folder/path id, numeric-canonical; frontmatter id is secondary**: A node's identity is the folder/path id, numeric-canonical (085 = 85); the id is written once, in the name when the pattern has an {id} slot, otherwise in frontmatter.
-- [0039](0039-an-edge-is-a-reference-as-written.md) **An edge is a reference as written; binding only sets its target**: An edge is one reference as written, keyed by (source, edge_type, key); origin never changes; binding only sets target_uri; node changes unbind affected references; links bind among accepted kinds.
-- [0050](0050-identity-is-global-per-kind-handles-are-per-parent.md) **Identity is global per kind; numbers under a parent are declared handles; names resolve lexically**: Every kind declares its id and a ref is `type/id`; a number under a parent is a declared handle (`ADR 0007`); names, aliases and handles resolve from the writer's scope outward, identity never.
-- [0090](0090-no-entity-exists-twice.md) **No entity exists twice; a delete can name the survivor**: An identical entity is never written twice; a merge collapses exact duplicates and asks about near-matches; delete takes replace_with so a duplicate's links move to the survivor.
+- [0016](0016-python-and-uv-pins.md) **Python and uv are pinned once each, and images read the pins**: one X.Y in .python-version; requires-python ">=X.Y", uncapped, pin inside; uv floored by required-version; images install the pinned uv.
+- [0024](0024-mise-pins-every-repo-tool.md) **mise pins every repo tool, locked**: Each repo pins the tools that build or test it exactly in mise.toml, locked in mise.lock; agent CLIs are never pinned, git gets a floor; uv keeps Python, global.json the .NET SDK.
+- [0025](0025-every-cli-answers-help.md) **every command answers --help and refuses what it does not know**: Every command and script answers `--help` with its usage and changes nothing, refuses an unknown flag, and acts only on the action given; built on a CLI library.
+- [0026](0026-checkpoints-follow-facts.md) **checkpoints follow facts about the repo, never its size; one override format**: Checkpoints apply because of facts (technology, surface, trait, what happens to a file), never file counts; the agent classifies the rest; every exception is one override. Amended 2026-11-28.
+- [0038](0038-no-written-any-in-the-shelf.md) **No written Any in the shelf; pyrefly explicit-any is an error**: No shelf code or test writes `Any`. pyrefly `explicit-any = error` holds everywhere; a place that truly cannot be typed carries `# pyrefly: ignore[explicit-any]  # boundary: <reason>`.
 
-## ontology
+## workflow
 
-- [0029](0029-two-layer-validation-jsonschema-ratchet.md) **Two-layer validation — JSON Schema for fields + ontology rules; save-time + sync-gate + ratchet**: Validate fields with JSON Schema and ontology structure with a2kay's own rules, at a write-time gate and a sync-gate, with a ratchet for legacy drift; reads never block.
-- [0031](0031-schemas-as-nodes-dedicated-verbs.md) **Schemas are nodes (for storage), managed by dedicated verbs; v1 hand-authored ontology**: Schemas are stored as nodes in the .a2kay/ config tree and managed by dedicated verbs, never generic entity.create; v1 ships a hand-authored bootstrap ontology on a fixed meta-schema.
-- [0037](0037-core-kinds.md) **Core kinds — what the engine names, it ships**: A kind the engine depends on is a core kind: packaged in code, always registered, never deletable; profile is the only one; bundled jobs declare their kinds; inbox_file becomes dropped_file.
-- [0038](0038-links-are-declared-in-the-ontology.md) **Links are declared in the ontology; the engine names no claim feature**: The ontology declares links, inline item kinds and field defaults; the engine names no claim feature; links are written [[target]]; edges are named after their field; basis is the reader's.
-- [0043](0043-ontology-v2-one-job-per-kind.md) **Ontology v2 — one job per kind**: Ontology v2: every kind has one job, in four layers (documents, signal, claim, option/decision/question/probe) plus lists, capture and containers; enforcement is generic kind conditions.
-- [0052](0052-every-rule-is-a-write-rule.md) **Every rule is a write rule; the doctor runs the same rules for data that arrived without a write**: a2kay cannot write what breaks its rules: each is checked before data lands and refused with its fix; the doctor runs the same rules on data that arrived without a write.
-- [0053](0053-kernel-kinds-renamed.md) **Kernel kinds renamed to plain words a cold agent reads right**: Kernel kinds use plain names; the explicit constitution view carries the notebook brief; vault format 2 converts legacy kinds.
-- [0055](0055-an-observation-is-one-dated-attributed-act-that-names-its-source.md) **An observation is one dated, attributed act that names its source; filed by month, never merged**: An observation passes five tests, cites its record, is filed by month; one speaker's repeat updates it, another's restates it; create lists near matches and never merges; a decision may be tentative.
-- [0056](0056-kernel-rules-are-served-the-vault-holds-only-the-owners.md) **The kernel's rules are served from a2kay; the vault's constitution holds only the owner's**: a2kay serves its plugins' constitution from the installed code, then the vault's own file, which holds only the owner's rules; migrate strips shipped kernel text.
-- [0062](0062-an-observation-names-its-source-or-says-it-is-lost.md) **An observation names its source, or says honestly that the source is lost**: An observation holds exactly one of derived_from (cite the record) and source_lost (a short reason); neither or both is refused; the doctor lists source_lost ones as info.
-- [0063](0063-conversation-kind.md) **A conversation is one kind; call, meeting, chat and email are its medium**: The kind `call` becomes `conversation` with a `medium` (call, meeting, chat, email); a chat or email thread is one, a dictation stays an inbox item; vault format 6.
-- [0065](0065-a-judgement-names-its-record.md) **A judgement names its record; an excerpt names the passage; a conversation goes in finished**: judgements cite a record or say source_lost; entities carry excerpts {record, at, quote}; a conversation goes in finished, keyed by channel and thread, a fuller one replacing it; vault format 7.
-- [0072](0072-the-warning-tier-retires-block-with-an-escape-or-a-counted-work-down.md) **The warning tier retires — a finding blocks the write (with an honest escape) or is a counted work-down item**: No warn tier: a finding blocks the write, or blocks unless the writer records an escape, or is a counted work-down list. The doctor fails only on a block; a shadowed name needs shadows.
-- [0075](0075-a-task-is-a-commitment-an-action-item-is-a-line-until-the-owner-files-it.md) **A task is a commitment; an action item is a line in the call until the owner files it**: A task is the commitment, with no second kind for a detected one; the owner files it, or a reading job files it as proposed, and only the owner moves it on. Every task list is a query.
-- [0076](0076-a-conversation-names-its-people-in-full-or-says-it-does-not-know.md) **A conversation names its people in full, or says it does not know**: A person in a conversation is a resolved person or an honest track label (others, S1); me is the owner; a first name that several persons answer to is refused at write.
-- [0081](0081-a-claim-is-an-assessment-under-a-research-a-quote-carries-its-language.md) **A claim is an assessment under a research; a quote carries its language and its translation**: a claim is an assessment under a research, not a new kind or plugin; the kernel gains excerpt lang and translation, evidence-cited excerpts and source author and lang, and loses assessment confidence.
-- [0083](0083-a-stage-is-a-kind-under-a-project-numbered-by-handle.md) **A stage is a kind under a project, numbered by a per-project handle**: stage is a kernel kind under a project, ordered by its per-project handle; a page names it with one link[stage]; project.stages is gone.
-- [0085](0085-the-research-names-the-projects-it-serves.md) **The research names the projects it serves**: project and research stay two kinds with no nesting; the dependent side names what it serves, so research.projects links the projects and project.research is gone.
-- [0087](0087-a-split-cuts-the-recording-into-conversations.md) **A split cuts one recording into one conversation per call**: The owner verb `entity split` (not MCP) cuts a transcript at cut points into the original (first part) and new conversations; audio stays whole on part one; a record keeps the original file hash.
-- [0088](0088-a-vault-copy-of-any-version-a2kay-shipped-of-a-kind-is-replaced.md) **A vault copy that is any version a2kay shipped of a kind file is replaced; an edited one is asked about**: migrate replaces a vault kind-file copy that equals any shipped version (shipped_kinds.json) and asks about an edited one that lacks a declaration; vault format 13.
-- [0091](0091-a-skill-is-a-kind-written-over-mcp-and-read-with-find-and-read.md) **A skill is a kind, written over MCP and read with find and read**: A skill is a kernel kind (name = id, description to 1024 characters, status starting draft) loaded with find and read, never the client's Skill tool; its files are ordinary attachments, never run.
-- [0092](0092-a-claim-challenges-across-kinds-and-never-retires-an-owners-decision.md) **A claim challenges across kinds and never retires an owner's decision**: An assessment may challenge a decision or observation and rest on a decision; only a decision supersedes an observation; no claim retires a decision or doc, and a decision is never evidence.
-- [0095](0095-a-record-not-kept-in-the-vault-names-where-it-is-kept.md) **A record not kept in the vault names where it is kept**: The inline kind `record` gains one optional generic field, `locator` (a URI such as `b2://bucket/<sha256>` or `file:///...`); with `stored: false` it points at the one copy that exists. Amends ADR 0054 and 0087.
-
-## packs
-
-- [0097](0097-a-bundled-pack-is-a-folder-of-the-package-behind-an-import-contract.md) **A bundled pack is a folder of the a2kay package behind an import contract**: An opt-in pack that needs dependencies ships inside the a2kay package under `backend/src/a2kay/packs/<name>/`, runs as a bundled job (ADR 0080), imports only the job SDK and shelf pieces, nothing in core imports it, and it is off until its config file exists.
-
-## process
-
-- [0048](0048-pocock-flow-replaces-openspec.md) **Matt Pocock's flow replaces OpenSpec; beads stays the tracker**: Grill against CONTEXT.md and the ADRs, spec in the epic bead, tickets as child beads, tests-first one ticket per commit; behaviour truth is the tests, with no separate spec documents.
-- [0049](0049-core-is-greenfield-migrations-are-isolated.md) **Core is greenfield; migrations live in an isolated package**: Core carries no backward compatibility; converting an older vault is the job of the separate a2kay_migrations package, run by `a2kay migrate`, which core never imports (an import-linter contract).
-- [0051](0051-the-vault-records-its-format-and-code-refuses-any-other.md) **The vault records its format; a2kay refuses any format but its own**: The vault records one integer, its format; a2kay reads only its own, refuses a newer vault (update), migrates an older one automatically when the plan is lossless and refuses it when lossy or unrecorded (supervised a2kay migrate); a shape-changing migration bumps it.
-- [0079](0079-the-full-local-gate-replaces-hosted-pipelines.md) **The full local gate replaces hosted pipelines**: The full local just check and hooks decide Done; no GitHub Actions checks or scheduled evals run (image build and deploy: ADR 0094).
-- [0094](0094-every-merge-to-main-deploys-on-the-homelab.md) **A push to main that changes the image builds it and deploys it on the homelab**: A push to main that changes the image's inputs builds, smoke-runs and publishes the image, then deploys it on the homelab; checks stay local (ADR 0079), rollback is a dispatch of the same workflow.
-
-## search
-
-- [0069](0069-rerank-is-two-stages-cpu-only.md) **Rerank in two stages on the CPU — a small cross-encoder scores all, bge re-reads the top 12**: A small multilingual cross-encoder (mmarco-mMiniLMv2-L12-H384, int8) scores every head candidate, then bge-reranker-v2-m3 int8 re-reads only the top 12 at 256 tokens; CPU only, no CoreML.
-- [0073](0073-embeddings-are-persisted-incremental-and-built-newest-first-in-the-background.md) **Embeddings are persisted, incremental, built newest first in the background, and never starve a find**: Vectors persist in the config volume and only changed text is embedded; text search works at once, finds say semantic partial, and a polite pass fills the vault newest first.
-
-## server
-
-- [0044](0044-restarts-are-rare-clients-reconnect.md) **Restarts are rare, and clients reconnect**: A server restart ends every MCP session and clients reconnect; keep restarts rare (upgrades only) and under 15 s, and give Claude Code the token as a fixed header over direct HTTP.
-- [0057](0057-lean-discovery-reads.md) **The discovery reads have compact forms; intro takes a list of kinds; a find cursor is a held token**: find(rows="compact") rows are ref, title, status; read(outline=true) describes the body; intro(kinds=[…]) shares field definitions; a find page's cursor is a 13-byte token the server holds.
-- [0060](0060-find-degrades-partial-then-related-and-says-what-it-filtered.md) **find degrades through partial matches before meaning, and says what its filter left out**: find ranks entities holding most of a question's terms before meaning, names the kinds a where field left out, and echoes the call when total is 0.
-- [0066](0066-a2kay-runs-as-a-container.md) **a2kay runs as a container — one vault, one server, no token, a network boundary**: A public image serves one vault, clones into an empty volume, keeps models in a volume, reports its wait on /healthz, and holds no token: the network is the boundary.
-- [0078](0078-the-web-ui-is-a-read-only-owner-surface-over-the-same-verbs.md) **The web UI is a read-only, owner-only surface over the same verbs**: a2kay's own light web UI, served to the owner on a local address, calls only the existing read verbs and is read-only in v1; Obsidian reads the vault but is never bundled.
-- [0082](0082-the-owner-ui-is-derived-from-the-ontology-and-the-ontology-only-hints.md) **The owner UI is derived from the ontology; the ontology only hints**: The owner UI is drawn from a model the server derives from the ontology; a kind's optional `ui:` block holds hints only (order, grouping, hiding, options, a queue), never look; no script names a kind.
-- [0086](0086-an-ask-is-a-queue-that-waits-while-its-answer-is-empty.md) **An ask is a queue that waits while its answer is empty**: A ui.queue may wait while one field is empty (owner optional), so open asks show on Triage; ask gets an optional `on` datetime as its time.
-- [0089](0089-an-entitys-web-link-is-built-from-the-request-the-caller-made.md) **An entity's web link is a pattern the server states once, from its own address**: The connect-time instructions tell an agent to name each entity as `[type/id](<base>/e/type/id)`, the base fixed at startup; `/e/<kind>/<id>` redirects to the web UI.
-- [0093](0093-the-ui-and-the-backend-are-two-pieces-joined-by-a-contract.md) **The UI and the backend are two pieces joined by a contract**: The web UI (ui/) and the Python backend are two software pieces in one repository, each built, tested and gated alone, joined only by a committed contract (schema, sample responses, kind names); neither reads the other's source.
-- [0098](0098-the-web-ui-is-a-typed-react-app-built-by-vite-and-committed.md) **The web UI is a typed React app built by Vite, with its build committed**: The web UI is rewritten as a TypeScript React app (Vite, Tailwind, shadcn, TanStack Query and Router, Zustand, valibot) at the newest majors; its Vite build is committed and shipped in the wheel, still served as plain files by the Python process; the UI stays derived from the ontology, read-only, and typed from the contract's OpenAPI.
-
-## storage
-
-- [0036](0036-file-layout-is-the-file-storage-rendering.md) **How an entity looks on disk is the file storage's rendering; the id is written once**: File layout is the file storage's rendering, not domain data: the id is written once, {n} is a position in the parent's folder, padding lives in names, and only file storage reads file_pattern.
-
-## tests
-
-- [0045](0045-domains-for-tests-and-code.md) **Seven domains, one set of names for tests and code**: Seven domains named by what the code is about (entities, index, attachments, jobs, history, owner, surface; kernel in code only) name both test folders and, over time, source packages.
-- [0047](0047-use-case-tests.md) **Use cases are tested as Gherkin goals through the real surface**: Use cases are Gherkin goals, one feature file per actor goal in a domain folder, driven through the real surface from one fixed step vocabulary; unit tests stay for pure logic and single-call rules.
-- [0067](0067-real-models-run-only-in-evals.md) **Real models run only in evals — never in the gate or CI**: just check and CI never load real weights; a test that needs one becomes an eval in evals/, run by just eval and explicit local runs against recorded baselines.
-
-## ui
-
-- [0099](0099-the-web-ui-is-divided-into-areas-areas-import-shared-never-each-other.md) **The web UI is divided into areas: areas import shared, never each other**: The web UI source is divided into areas (`overview`, `entity`, `kind-list`, `kit`), each owning its page, components, lib code and tests (the CSS is utilities and shadcn: no area css); what two areas need lives in `shared/`; an area never imports another area, `shared/` never imports an area or the app, and the gate's `arch` step (dependency-cruiser) enforces it.
-- [0100](0100-generated-types-and-valibot-schemas-come-from-orval-not-hey-api.md) **Generated types and valibot schemas come from Orval, not hey-api**: The UI's TypeScript types and valibot schemas are generated from contract/openapi.json by Orval 8.52.0 (pinned exactly, run from frontend/ on TypeScript 7, no second package); the query hooks are generated too (see Hooks), every reply validated through the generated schemas by one hand-written mutator; the generated-keys test guards that no schema drops a key.
+- [0006](0006-aggressive-capitalization-reconcile-later.md) **Promote aggressively at writing time, reconcile later**: Generic substrate is promoted to the shelf when you write it, on a self-assessed "feels reusable"; adoption stays conservative and a mandatory reconcile pass prunes over-promotion.
+- [0007](0007-evolve-on-monotonic-contracts.md) **Evolve on monotonic contracts**: Evolve the one package to the richer superset instead of cutting a sibling; converge on a contract that exposes more and loses no capability, and keep a narrower one only for a stated requirement.
+- [0009](0009-close-the-loop-on-every-mutating-workflow.md) **Close the loop on every mutating workflow**: PROMOTE, RECEIVE and RECONCILE are done only when catalog, ledger and the main branch agree: just catalog, a ledger row per event, just check green, merged and pushed, worktree removed.
+- [0010](0010-generic-first-specific-second.md) **Generic first, consumer second**: Define a package's capability across the whole class of inputs first, then let the live consumer only rank what ships by default versus opt-in; never narrow the grid to one consumer's diet.
+- [0011](0011-benchmarking-is-a-named-workflow.md) **Benchmarking is a named workflow (BENCH)**: Contested keep-vs-replace and build-vs-adopt calls between tools are decided by the BENCH workflow on isolated, model-free, dated evidence, not by reputation or inheritance.
+- [0012](0012-sharp-edges-are-a-promotion-trigger.md) **Sharp edges are a promotion trigger**: A bug rooted in a dependency's behaviour is a promotion trigger fired at bugfix time; the lesson ships as a feature of a capability package, never as a library-shaped package.
+- [0013](0013-promote-to-be-challenged.md) **Promote to be challenged**: Unproven shape and unfinished verification do not hold a promotion; promote real substrate so a second consumer can challenge it, with its verification lane in the local gate. Amended 2026-11-28.
+- [0015](0015-ergonomics-is-a-capability.md) **Ergonomics is a capability**: A verbose-but-correct dependency is a promotion trigger; any-* promises a whole domain, not a backend swap, and where a domain has a thing, promote the thing, not a bag of functions.
 
 ## Proposed, not in force
 
-- [0034](0034-attachment-ingestion-mode-matched-widget-first.md) **Attachment ingestion — mode-matched, widget-first for remote**: No single ingress: match the mechanism to the deployment mode (file_path same-host, FastMCP upload widget, drop-dir sweep, guarded fetch-URL), drop inline bytes, store and commit the original.
-- [0035](0035-config-layer-and-native-autostart.md) **Typed config layer + native single-layer autostart per OS**: A typed config.toml the app resolves itself (env vars override, platformdirs paths), and a static native autostart per OS (launchd, systemd user, Task Scheduler) with no app-level supervisor.
-- [0042](0042-packs-ship-solutions.md) **A pack ships a solution — kinds, importers, tools and screens**: A pack ships a finished solution (kinds, importers, tools, screens, skills), only adds to the core ontology, is versioned with migrations, budgets model calls, and the engine stays model-free.
-- [0046](0046-knowledge-folder-and-repo-vaults.md) **The knowledge folder, and vaults inside project repositories**: The knowledge folder holds Vault/ (MCP-only for agents) and a self-emptying Import/; working files live in ~/Workspaces/<project>; a repo vault leaves history to git.
-- [0058](0058-a-body-from-a-local-file.md) **A write takes its body from a local file under the attach guard and returns the body's hash**: create and update take body_file={local_file, strip_front_matter}, read under the attach guard (same host, vault and attach folders, UTF-8 up to 2 MiB); the result carries body_sha256.
-- [0059](0059-set-changes-need-no-version.md) **An update that only adds or removes set members needs no version**: update takes add/remove without version when they are its only arguments; they are commutative, so a conflict is impossible by construction.
-- [0061](0061-batch-create.md) **Many creates are one create call with items, shared top-level values and $name back-references; one commit**: create takes items (up to 100); the type, parent, fields and attach beside them default every item; ref_as names an item $name; one write scope, one commit; each item gets its result or refusal.
+- [0032](0032-one-local-service-domain-package.md) **Local serving belongs to one held service**: Group local ASGI access, readiness, serving and discovery in any-local-service; reuse token and scope primitives and keep consumer policy in the apps.
+- [0040](0040-graphql-is-a-surface-of-the-verb-registry.md) **GraphQL is a surface of the verb registry, built by verbs-graphql**: Any verbs app gets POST /graphql from verbs-graphql: each opted-in verb is projected from its annotations; an optional resource model adds native types. Supersedes the GraphQL refusal in 0037.
```

### `docs/agents/architecture.md` — a2kay → ogy

Diff stat: 1 selected file/region changed, 2 insertions(+), 2 deletions(-).

```diff
--- a2kay/docs/agents/architecture.md
+++ ogy/docs/agents/architecture.md
@@ -5,14 +5,14 @@
 
 ## Layers
 
-The layer map: `backend/pyproject.toml [tool.importlinter]`. Read it there; it is never restated here.
+The layer map: ``[tool.importlinter]` in `pyproject.toml``. Read it there; it is never restated here.
 
 ## Rules
 
 - **Core is framework-free**: no UI, engine, web, database or OS API in the layer holding the rules.
 - Dependencies point inward only: shell → core, never the reverse.
 - Wire in one **composition root**; the core receives what it needs.
-- The layer map lives in one file the tool reads (`backend/pyproject.toml [tool.importlinter]`); never restate it in prose.
+- The layer map lives in one file the tool reads (``[tool.importlinter]` in `pyproject.toml``); never restate it in prose.
 - Banned APIs (clock, random, global state, network in the core): one list, a reason per entry (Python:
   `[tool.ruff.lint.flake8-tidy-imports.banned-api]`, run by `ruff check`).
 - A new edge the map forbids = a design change → ask the owner, update the map in its own commit.
```

### `docs/agents/architecture.md` — a2kay → shelf

Diff stat: 1 selected file/region changed, 2 insertions(+), 2 deletions(-).

```diff
--- a2kay/docs/agents/architecture.md
+++ shelf/docs/agents/architecture.md
@@ -5,14 +5,14 @@
 
 ## Layers
 
-The layer map: `backend/pyproject.toml [tool.importlinter]`. Read it there; it is never restated here.
+The layer map: `[tool.importlinter] in pyproject.toml; the tools/ layer: tools/arch_rules/arch_rules.py`. Read it there; it is never restated here.
 
 ## Rules
 
 - **Core is framework-free**: no UI, engine, web, database or OS API in the layer holding the rules.
 - Dependencies point inward only: shell → core, never the reverse.
 - Wire in one **composition root**; the core receives what it needs.
-- The layer map lives in one file the tool reads (`backend/pyproject.toml [tool.importlinter]`); never restate it in prose.
+- The layer map lives in one file the tool reads (`[tool.importlinter] in pyproject.toml; the tools/ layer: tools/arch_rules/arch_rules.py`); never restate it in prose.
 - Banned APIs (clock, random, global state, network in the core): one list, a reason per entry (Python:
   `[tool.ruff.lint.flake8-tidy-imports.banned-api]`, run by `ruff check`).
 - A new edge the map forbids = a design change → ask the owner, update the map in its own commit.
```

### `docs/agents/health.md` — a2kay → ogy

Diff stat: 1 selected file/region changed, 4 insertions(+), 4 deletions(-).

```diff
--- a2kay/docs/agents/health.md
+++ ogy/docs/agents/health.md
@@ -2,14 +2,14 @@
 # Health signals
 
 Read before planning. A bad trend = a defect in slicing or the system, never noise. Only excuse: `phase = "early"`, and even then the
-trend must turn within weeks. The task-loop dashboard and run retro compute them weekly; never by hand. `backend/src/a2kay/app.py, backend/src/a2kay/serve.py, backend/pyproject.toml` =
-this repo's shared hot files; `backend/src/a2kay/core/` = its Core folder.
+trend must turn within weeks. The task-loop dashboard and run retro compute them weekly; never by hand. ``src/ogy/cli.py`, `pyproject.toml`` =
+this repo's shared hot files; ``src/ogy/`` = its Core folder.
 
 | signal | healthy trend | a bad trend means | planner action |
 |---|---|---|---|
-| Core churn: share of beads touching `backend/src/a2kay/core/` | falling | slicing is bad or the Core contract is wrong | plan the contract fix as its own bead first |
+| Core churn: share of beads touching ``src/ogy/`` | falling | slicing is bad or the Core contract is wrong | plan the contract fix as its own bead first |
 | single-feature beads: share touching one feature folder only | rising | features reach into each other or into shared files | file the split of the shared file or contract |
-| hot-file edits per bead (`backend/src/a2kay/app.py, backend/src/a2kay/serve.py, backend/pyproject.toml`) | falling | a shared file needs a per-feature split | file the split bead |
+| hot-file edits per bead (``src/ogy/cli.py`, `pyproject.toml``) | falling | a shared file needs a per-feature split | file the split bead |
 | first-pass landing: beads landed with 1 stage and no send-back | rising | beads too big or plans vague | split smaller; sharpen the scenarios |
 | affected-test narrowing: share of tests safely skipped | rising | the dependency graph is too coupled | decouple the modules |
 | gate red after the writer's checks were green | about 0 | the writer's checks miss a gate step | move that step into the writer's checks |
```

### `docs/agents/health.md` — a2kay → shelf

Diff stat: 1 selected file/region changed, 4 insertions(+), 4 deletions(-).

```diff
--- a2kay/docs/agents/health.md
+++ shelf/docs/agents/health.md
@@ -2,14 +2,14 @@
 # Health signals
 
 Read before planning. A bad trend = a defect in slicing or the system, never noise. Only excuse: `phase = "early"`, and even then the
-trend must turn within weeks. The task-loop dashboard and run retro compute them weekly; never by hand. `backend/src/a2kay/app.py, backend/src/a2kay/serve.py, backend/pyproject.toml` =
-this repo's shared hot files; `backend/src/a2kay/core/` = its Core folder.
+trend must turn within weeks. The task-loop dashboard and run retro compute them weekly; never by hand. `uv.lock, .config/mise.lock, the generated catalog indexes` =
+this repo's shared hot files; `packages/*/src contracts and catalog/` = its Core folder.
 
 | signal | healthy trend | a bad trend means | planner action |
 |---|---|---|---|
-| Core churn: share of beads touching `backend/src/a2kay/core/` | falling | slicing is bad or the Core contract is wrong | plan the contract fix as its own bead first |
+| Core churn: share of beads touching `packages/*/src contracts and catalog/` | falling | slicing is bad or the Core contract is wrong | plan the contract fix as its own bead first |
 | single-feature beads: share touching one feature folder only | rising | features reach into each other or into shared files | file the split of the shared file or contract |
-| hot-file edits per bead (`backend/src/a2kay/app.py, backend/src/a2kay/serve.py, backend/pyproject.toml`) | falling | a shared file needs a per-feature split | file the split bead |
+| hot-file edits per bead (`uv.lock, .config/mise.lock, the generated catalog indexes`) | falling | a shared file needs a per-feature split | file the split bead |
 | first-pass landing: beads landed with 1 stage and no send-back | rising | beads too big or plans vague | split smaller; sharpen the scenarios |
 | affected-test narrowing: share of tests safely skipped | rising | the dependency graph is too coupled | decouple the modules |
 | gate red after the writer's checks were green | about 0 | the writer's checks miss a gate step | move that step into the writer's checks |
```

### `docs/agents/mcp.md` — a2kay → ogy

Diff stat: 1 selected file/region changed, 1 insertions(+), 1 deletions(-).

```diff
--- a2kay/docs/agents/mcp.md
+++ ogy/docs/agents/mcp.md
@@ -2,7 +2,7 @@
 # MCP server conventions
 
 Framework layer on [python.md](python.md) (every Python rule applies) for a Python MCP server on the standalone `fastmcp`
-package. `backend/` = the folder holding the `pyproject.toml` that declares `fastmcp`.
+package. ``.`` = the folder holding the `pyproject.toml` that declares `fastmcp`.
 
 ## Tools per role
 
```

### `docs/agents/python.md` — a2kay → ogy

Diff stat: 1 selected file/region changed, 11 insertions(+), 11 deletions(-).

```diff
--- a2kay/docs/agents/python.md
+++ ogy/docs/agents/python.md
@@ -7,14 +7,14 @@
 
 | role | tool | run by |
 |---|---|---|
-| toolchain | uv | `uv sync` (from `backend/`; `just install` on a fresh clone) |
-| formatter | ruff format | `just check` (`lint-changed`) |
-| linter | ruff check | `just check` (`lint-changed`); `just lint` over everything |
-| types | pyrefly (preset `strict`) | `just typecheck` |
-| spelling | codespell | `just check` (`lint-changed`) |
-| dependencies | deptry, `uv lock --check` | `just deps` |
-| tests | pytest through gate-runner, one unit per domain | `just test` |
-| coverage | none | no floor declared: a skipped unit passed on the same input (AGENTS.md §1) |
+| toolchain | uv | `uv sync` |
+| formatter | ruff format | `uv run ruff format .` |
+| linter | ruff check | `uv run ruff check .` |
+| types | pyrefly | `uv run pyrefly check` |
+| spelling | codespell | `uv run codespell` |
+| dependencies | deptry | `just deps` |
+| tests | pytest through gate-runner | `just test` |
+| coverage | pytest-cov, floor 65 | `just check-all` |
 | architecture | import-linter | `just arch` |
 | hooks | prek | `.config/pre-commit-config.yaml` |
 
```

### `docs/agents/python.md` — a2kay → shelf

Diff stat: 1 selected file/region changed, 12 insertions(+), 12 deletions(-).

```diff
--- a2kay/docs/agents/python.md
+++ shelf/docs/agents/python.md
@@ -7,16 +7,16 @@
 
 | role | tool | run by |
 |---|---|---|
-| toolchain | uv | `uv sync` (from `backend/`; `just install` on a fresh clone) |
-| formatter | ruff format | `just check` (`lint-changed`) |
-| linter | ruff check | `just check` (`lint-changed`); `just lint` over everything |
-| types | pyrefly (preset `strict`) | `just typecheck` |
-| spelling | codespell | `just check` (`lint-changed`) |
-| dependencies | deptry, `uv lock --check` | `just deps` |
-| tests | pytest through gate-runner, one unit per domain | `just test` |
-| coverage | none | no floor declared: a skipped unit passed on the same input (AGENTS.md §1) |
-| architecture | import-linter | `just arch` |
-| hooks | prek | `.config/pre-commit-config.yaml` |
+| toolchain | uv, committed `uv.lock`, declared Python range or `.python-version` | `uv sync` |
+| formatter | `ruff format` | `just format` (check in the gate) |
+| linter | `ruff check`, the shelf's rule set from `[tool.ruff.lint]` | `just lint` |
+| types | pyrefly, `preset = "strict"` | `just typecheck` |
+| spelling | codespell | `just spell` |
+| dependencies | deptry (unused, missing, transitive) | `just deps` |
+| tests | pytest, strict markers, xdist | `just test` (the tests the change reaches; `just test-all` runs every one) |
+| coverage | pytest-cov with a floor just below current | in `just test` |
+| architecture | import-linter contracts in `[tool.importlinter]`; ruff TID251 banned-api for banned APIs | `just arch` (banned APIs ride `just lint`); see [architecture.md](architecture.md) |
+| hooks | prek: ruff check and ruff format on staged `.py` | [gate.md](gate.md) |
 
 One tool per role, strictest preset.
 
```

### `docs/agents/testing.md` — a2kay → ogy

Diff stat: 1 selected file/region changed, 3 insertions(+), 3 deletions(-).

```diff
--- a2kay/docs/agents/testing.md
+++ ogy/docs/agents/testing.md
@@ -31,10 +31,10 @@
 
 | the behaviour is | the test is | it goes in |
 |---|---|---|
-| something an actor does or sees | a scenario | `backend/tests/usecases/` |
-| one function's logic or a single-call rule | a unit test, table-style | `backend/tests/`, mirroring the source path |
+| something an actor does or sees | a scenario | ``tests/` (pytest functions or classes; end-to-end ones drive `ogy.cli.run` on a throwaway repository from `tests/conftest.py`)` |
+| one function's logic or a single-call rule | a unit test, table-style | ``tests/test_<module>.py`, one file per source module`, mirroring the source path |
 | a shelf package's own contract | that package's tests, in the shelf | never here; one wiring scenario here |
-| an architecture rule | the architecture check ([architecture.md](architecture.md)) | `backend/pyproject.toml [tool.importlinter], guarded by backend/tests/test_layer_contract.py` |
+| an architecture rule | the architecture check ([architecture.md](architecture.md)) | ``[tool.importlinter]` in `pyproject.toml`, run by `just arch`` |
 
 ## Slow tests
 
```

### `docs/agents/testing.md` — a2kay → shelf

Diff stat: 1 selected file/region changed, 3 insertions(+), 3 deletions(-).

```diff
--- a2kay/docs/agents/testing.md
+++ shelf/docs/agents/testing.md
@@ -31,10 +31,10 @@
 
 | the behaviour is | the test is | it goes in |
 |---|---|---|
-| something an actor does or sees | a scenario | `backend/tests/usecases/` |
-| one function's logic or a single-call rule | a unit test, table-style | `backend/tests/`, mirroring the source path |
+| something an actor does or sees | a scenario | `packages/<name>/tests/features/` |
+| one function's logic or a single-call rule | a unit test, table-style | `packages/<name>/tests/`, mirroring the source path |
 | a shelf package's own contract | that package's tests, in the shelf | never here; one wiring scenario here |
-| an architecture rule | the architecture check ([architecture.md](architecture.md)) | `backend/pyproject.toml [tool.importlinter], guarded by backend/tests/test_layer_contract.py` |
+| an architecture rule | the architecture check ([architecture.md](architecture.md)) | `tests/` |
 
 ## Slow tests
 
```

### `justfile` — a2kay → ogy

Diff stat: 1 selected file/region changed, 71 insertions(+), 97 deletions(-).

```diff
--- a2kay/justfile
+++ ogy/justfile
@@ -1,116 +1,90 @@
 import '.config/blueprint/guards.just'
 
-import '.config/blueprint/workflows.just'
-
 import '.config/blueprint/node.just'
-import '.config/blueprint/images.just'
-import '.config/blueprint/generated.just'
 
 set allow-duplicate-recipes
-
-# The gate's common recipes (check, steps, guard, preset, blueprint, secrets, beads-lint, ...) are rendered into .blueprint/ by `uv run --project backend blueprint gate render`;
-# a recipe defined below replaces the rendered one of the same name.
 import '.config/blueprint/base.just'
 import '.config/blueprint/python.just'
 import '.config/blueprint/shell.just'
 
-# Definition of Done: `just check` green over the WHOLE repo -- no carve-outs (AGENTS.md §1).
-#
-# The runner is just (the shelf's ADR 0023): pinned in mise.toml (the Python stack lives in
-# backend/, so there is no root pyproject to carry it), run as `just <recipe>`. Each recipe is one tool doing one job; `check` is the gate.
-#
-# No backticks anywhere in this file: `just --dry-run` evaluates them, and blueprint's
-# gate.one-command dry-runs `check` and reads this graph from `just --dump --dump-format json`.
-# Anything that needs a command's output lives inside a recipe line or a `[script]` recipe.
-
 set shell := ["bash", "-euo", "pipefail", "-c"]
 
-# The gate leaves one layer out: `slow` (over 3.5 s for a stated reason, `uv run pytest -n auto -m slow`). The
-# models are fake in every test, a2kay children included (`A2KAY_FAKE_MODELS`, `backend/tests/conftest.py`),
-# so the gate needs no download; what a real model embeds is an eval (`just eval models`, ADR 0067).
+# Install the locked environment.
+install:
+    uv sync --frozen
 
-# The contract the web UI and the backend meet at (epic a2kay-bde0): `contract/schema.json` from the wire models, one
-# real reply per call the UI makes in `contract/samples/`, and the shipped kind names in `contract/kinds.json`. This
-# rewrites them; run it after a wire model, a shipped kind or a verb's reply changes. Running it twice changes nothing.
+# The CLI from this checkout: just ogy check --rev .
+[positional-arguments]
+ogy *args:
+    uv run --frozen --no-sync python -I -m ogy "$@"
+
+# The independent, read-only v3 checker.
+[positional-arguments]
+ogy3 *args:
+    uv run --frozen --no-sync python -I -m ogy.v3 "$@"
+
+# Run the tests, then write built lines from their JUnit report with `ogy stamp --report` (src/ogy/stamping.py): any runner's report
+# works the same. The old report goes first, so a run that dies cannot stamp a stale one; a red run still stamps (a failed proof
+# deletes its line) and the exit status is the tests'.
+[positional-arguments]
+[script]
+stamp *args:
+    set +e  # a red test run must still reach the stamp below
+    report=.ogy-report.xml
+    rm -f "$report"
+    uv run --frozen --no-sync pytest --junitxml="$report" "$@"
+    tests=$?
+    if [ -f "$report" ]; then
+        uv run --frozen --no-sync python -I -m ogy stamp --report "$report"
+        stamped=$?
+    else
+        echo "stamp: pytest wrote no report (it did not start); nothing stamped" >&2
+        stamped=2
+    fi
+    rm -f "$report"
+    if [ "$tests" -ne 0 ]; then exit "$tests"; fi
+    exit "$stamped"
+
+# Sync the tracker (bd today) from `ogy work --tracker` through shelf's any-tracker (tools/ogy_beads.py): shows the plan; --apply writes it, from main's tip only.
+[positional-arguments]
+tasks *args:
+    uv run --frozen --no-sync python -I tools/ogy_beads.py "$@"
+
+# Shell formatting: shfmt -d over every tracked script (style in .editorconfig); a diff and exit 1 when unformatted.
 [group('gate')]
-contract:
-    uv run --project backend python backend/tools/contract/contract.py
+[script]
+shfmt:
+    command -v shfmt >/dev/null || { echo "shfmt: not installed -- run just tools" >&2; exit 2; }
+    git ls-files -z '*.sh' | xargs -0 -r shfmt -d
 
-# A fresh clone, ready to work: the backend's locked environment, the frontend's locked packages and the commit hooks. The tools
-# themselves (uv, just, node, prek, ...) come from `mise install` first (mise.toml pins them).
-[group('setup')]
-install:
-    uv sync --project backend --locked
-    pnpm install --frozen-lockfile --dir frontend
-    pnpm --dir frontend exec playwright install chromium
-    prek install
+# Shell tests: bats over tests/shell, scripts run in a temporary folder with their external binaries stubbed.
+[group('gate')]
+[script]
+shell-test:
+    command -v bats >/dev/null || { echo "shell-test: bats is not installed -- run just tools" >&2; exit 2; }
+    bats tests/shell
 
-# The accessibility checkup (on demand, never in `check` or `check-all`, strategy 2026-12-11 section 4): axe-core in Chromium over the
-# UI vault (backend/tools/contract/ui_vault.py, a real a2kay on a seeded throwaway vault, fake models) and the committed frontend/dist,
-# four routes in light and dark. Writes frontend/test-results/a11y/report.md (P1 critical, P2 serious, P3 the rest, check = axe cannot
-# decide), report.json and a PNG per violating node; exits 1 on a P1 or P2. `just a11y entity` runs the states whose name contains it.
-[group('test')]
+# The knowledge base, through `ogy hook` (src/ogy/hooks.py), which runs the landing checks (an unfinished layer, a word nobody
+# agreed) only on a land: in a push (prek's variables name its first ref), when the remote ref is the land branch (`land` in
+# ogy.yml); else when the branch checked out is. An ordinary branch gets the plain `ogy check`. The hooks `ogy init` writes call the same entry point.
+[group('gate')]
 [script]
-[working-directory('frontend')]
-a11y route='.':
-    exec pnpm exec playwright test --project=a11y --grep "{{ route }}"
+kb:
+    ogy=(uv run --frozen --no-sync python -I -m ogy)
+    if [ -n "${PRE_COMMIT_REMOTE_BRANCH:-}" ]; then
+        printf '%s %s %s %s\n' "$PRE_COMMIT_LOCAL_BRANCH" "$PRE_COMMIT_TO_REF" "$PRE_COMMIT_REMOTE_BRANCH" "${PRE_COMMIT_FROM_REF:-0}" | "${ogy[@]}" hook pre-push
+    else
+        "${ogy[@]}" hook gate
+    fi
 
-# The layout probes (T2 of the UI testing strategy): computed style and geometry in Chromium over the same UI vault, one test per
-# browser-pass defect (frontend/tests/browser/layout/). Not in `check`; `check-all` runs it as the step of the same name (its inputs are
-# never changed, so `check` skips it until T9 promotes it). `just ui-browser entity` runs the tests whose title or file contains it.
-[group('test')]
-[script]
-[working-directory('frontend')]
-ui-browser filter='.':
-    exec pnpm exec playwright test --project=browser --grep "{{ filter }}"
+# The gate's one extension point (see .config/blueprint/base.just).
+[private]
+check-extra: shfmt shell-test kb
 
-# The one app: frontend/dist (the committed Vite build; `just frontend::build` makes it) into the backend package (tools/build_static.py;
-# no node needed), then the wheel (backend/dist/). The installed wheel serves the UI from `a2kay/ui`.
-[group('setup')]
-build:
-    python3 tools/build_static.py
-    uv build --project backend --wheel
+# The TypeScript front end in ui/ (pnpm, versions pinned in .config/mise.toml and ui/package.json). It is built into
+# src/ogy/web/static/ and committed. Installing, building (`ui::build`) and the stale-build check (`ui::build-check`) are blueprint's; the committed folder is `build` on the `ui` module in `.config/blueprint.toml`.
 
-# The owner's install (the Mac): a2kay as a uv tool holding exactly the versions uv.lock pins. A bare
-# `uv tool install` resolves afresh and ignores the lock (a2kay-spf5). Run it again after each git pull;
-# `a2kay status` and the server's /healthz report when the environment differs from the lock.
-install-owner:
-    python3 tools/owner_install/owner_install.py install
-
-# The archive gate's frozen reinstall (a2kay-p0h0.100): `git archive` HEAD into a temp dir (so no .git, and
-# only committed files), reinstall it from uv.lock into a disposable venv and compare the installed
-# distributions with the lock (core/lock_drift). Never touches the owner's uv tool, vault or config.
-# Needs a uv cache or network for the locked wheels, so it is a release lane, not a `check` step.
-[script]
-archive-verify:
-    dir=$(mktemp -d); trap 'rm -rf "$dir"' EXIT
-    git archive HEAD | tar -x -C "$dir"
-    python3 "$dir/tools/owner_install/owner_install.py" verify --root "$dir"
-
-# The evals (`evals/`, ADR 0067): every check that needs real model weights, each one folder with a
-# `__main__`, run warm and compared with the baseline recorded beside it. `just eval` runs them all,
-# `just eval retrieval` one. Never part of `check`: they load real models (minutes, gigabytes).
-# Reports: `backend/.eval/<name>/`. The retrieval eval loads the embedding model (~1 min); the models eval
-# (`evals/models/`) pulls what the cache misses, then checks both models on their real weights.
-[script]
-[working-directory('backend')]
-eval *names:
-    all=(); for d in evals/*/__main__.py; do d=${d%/__main__.py}; all+=("${d#evals/}"); done
-    # Words starting with "-" are flags for each eval (`just eval retrieval --floor`); the rest are eval names.
-    picked=(); flags=(); for w in {{ names }}; do case "$w" in -*) flags+=("$w");; *) picked+=("$w");; esac; done
-    [ "${#picked[@]}" -gt 0 ] || picked=("${all[@]}")
-    for n in "${picked[@]}"; do
-        [ -f "evals/$n/__main__.py" ] || { echo "eval: no eval named $n (evals: ${all[*]})" >&2; exit 2; }
-    done
-    for n in "${picked[@]}"; do
-        echo "--- eval $n" >&2
-        uv run python -m "evals.$n" --out-dir ".eval/$n" ${flags[@]+"${flags[@]}"}
-    done
-
-# Filing eval (a2kay-wl94.20): cold agents file fictional call, 1:1 and dictation material into a
-# generated vault, one isolated folder per run. Subcommands: `vault` (template), `prepare` / `batch`
-# (run folders and the prompts), `measure` (the numbers table). A person or an orchestrating agent runs
-# the prompts; no model is called here and none of it is in `check`. See evals/filing/README.md.
-[working-directory('backend')]
-eval-filing *args:
-    uv run python -m evals.filing {{ args }}
+# The release gate: `check`, then every test with the coverage floor (`fail_under` in pyproject.toml).
+[group('gate')]
+check-all: check
+    uv run pytest --cov
```

### `justfile` — a2kay → delegate

Diff stat: 1 selected file/region changed, 52 insertions(+), 100 deletions(-).

```diff
--- a2kay/justfile
+++ delegate/justfile
@@ -1,116 +1,68 @@
-import '.config/blueprint/guards.just'
+set minimum-version := '1.58.0'
+mod console
+set script-interpreter := ['bash', '-euo', 'pipefail']
 
-import '.config/blueprint/workflows.just'
+# Main's gate, extended with the adopted profiles.
+check: lint types rules lock format dependencies test spell stdlib-shadow dep-audit shell-check console-check blueprint
 
-import '.config/blueprint/node.just'
-import '.config/blueprint/images.just'
-import '.config/blueprint/generated.just'
+# Release adds the complete unittest entrypoint to the regular gate.
+check-all: check
+    uv run --locked python -m unittest discover -s tests
 
-set allow-duplicate-recipes
+release-check: check-all
 
-# The gate's common recipes (check, steps, guard, preset, blueprint, secrets, beads-lint, ...) are rendered into .blueprint/ by `uv run --project backend blueprint gate render`;
-# a recipe defined below replaces the rendered one of the same name.
-import '.config/blueprint/base.just'
-import '.config/blueprint/python.just'
-import '.config/blueprint/shell.just'
+[script]
+lint:
+    uv tool run "ruff@$(just pin ruff)" check
 
-# Definition of Done: `just check` green over the WHOLE repo -- no carve-outs (AGENTS.md §1).
-#
-# The runner is just (the shelf's ADR 0023): pinned in mise.toml (the Python stack lives in
-# backend/, so there is no root pyproject to carry it), run as `just <recipe>`. Each recipe is one tool doing one job; `check` is the gate.
-#
-# No backticks anywhere in this file: `just --dry-run` evaluates them, and blueprint's
-# gate.one-command dry-runs `check` and reads this graph from `just --dump --dump-format json`.
-# Anything that needs a command's output lives inside a recipe line or a `[script]` recipe.
+[script]
+types:
+    project_python=$(uv run --locked python -c 'import sys; print(sys.executable)')
+    uv tool run --from "pyrefly@$(just pin pipx:pyrefly)" pyrefly check --python-interpreter-path "$project_python"
 
-set shell := ["bash", "-euo", "pipefail", "-c"]
+rules:
+    PYTHONPATH=src uv tool run --from "import-linter@$(just pin pipx:import-linter)" lint-imports
+    uv run --locked python -m unittest discover -s tests -p test_rules.py
 
-# The gate leaves one layer out: `slow` (over 3.5 s for a stated reason, `uv run pytest -n auto -m slow`). The
-# models are fake in every test, a2kay children included (`A2KAY_FAKE_MODELS`, `backend/tests/conftest.py`),
-# so the gate needs no download; what a real model embeds is an eval (`just eval models`, ADR 0067).
+lock:
+    uv lock --check
 
-# The contract the web UI and the backend meet at (epic a2kay-bde0): `contract/schema.json` from the wire models, one
-# real reply per call the UI makes in `contract/samples/`, and the shipped kind names in `contract/kinds.json`. This
-# rewrites them; run it after a wire model, a shipped kind or a verb's reply changes. Running it twice changes nothing.
-[group('gate')]
-contract:
-    uv run --project backend python backend/tools/contract/contract.py
+[script]
+format:
+    uv tool run "ruff@$(just pin ruff)" format --check
 
-# A fresh clone, ready to work: the backend's locked environment, the frontend's locked packages and the commit hooks. The tools
-# themselves (uv, just, node, prek, ...) come from `mise install` first (mise.toml pins them).
-[group('setup')]
-install:
-    uv sync --project backend --locked
-    pnpm install --frozen-lockfile --dir frontend
-    pnpm --dir frontend exec playwright install chromium
-    prek install
+dependencies:
+    uv run --locked deptry .
 
-# The accessibility checkup (on demand, never in `check` or `check-all`, strategy 2026-12-11 section 4): axe-core in Chromium over the
-# UI vault (backend/tools/contract/ui_vault.py, a real a2kay on a seeded throwaway vault, fake models) and the committed frontend/dist,
-# four routes in light and dark. Writes frontend/test-results/a11y/report.md (P1 critical, P2 serious, P3 the rest, check = axe cannot
-# decide), report.json and a PNG per violating node; exits 1 on a P1 or P2. `just a11y entity` runs the states whose name contains it.
-[group('test')]
-[script]
-[working-directory('frontend')]
-a11y route='.':
-    exec pnpm exec playwright test --project=a11y --grep "{{ route }}"
+test:
+    uv run --locked pytest --cov=delegate --cov-report=term-missing
 
-# The layout probes (T2 of the UI testing strategy): computed style and geometry in Chromium over the same UI vault, one test per
-# browser-pass defect (frontend/tests/browser/layout/). Not in `check`; `check-all` runs it as the step of the same name (its inputs are
-# never changed, so `check` skips it until T9 promotes it). `just ui-browser entity` runs the tests whose title or file contains it.
-[group('test')]
-[script]
-[working-directory('frontend')]
-ui-browser filter='.':
-    exec pnpm exec playwright test --project=browser --grep "{{ filter }}"
+spell:
+    uv run --locked codespell
 
-# The one app: frontend/dist (the committed Vite build; `just frontend::build` makes it) into the backend package (tools/build_static.py;
-# no node needed), then the wheel (backend/dist/). The installed wheel serves the UI from `a2kay/ui`.
-[group('setup')]
-build:
-    python3 tools/build_static.py
-    uv build --project backend --wheel
+stdlib-shadow:
+    uv run --locked python -m blueprint.stdlib_shadow
 
-# The owner's install (the Mac): a2kay as a uv tool holding exactly the versions uv.lock pins. A bare
-# `uv tool install` resolves afresh and ignores the lock (a2kay-spf5). Run it again after each git pull;
-# `a2kay status` and the server's /healthz report when the environment differs from the lock.
-install-owner:
-    python3 tools/owner_install/owner_install.py install
+dep-audit:
+    uv run --locked python -m blueprint.dep_audit
 
-# The archive gate's frozen reinstall (a2kay-p0h0.100): `git archive` HEAD into a temp dir (so no .git, and
-# only committed files), reinstall it from uv.lock into a disposable venv and compare the installed
-# distributions with the lock (core/lock_drift). Never touches the owner's uv tool, vault or config.
-# Needs a uv cache or network for the locked wheels, so it is a release lane, not a `check` step.
-[script]
-archive-verify:
-    dir=$(mktemp -d); trap 'rm -rf "$dir"' EXIT
-    git archive HEAD | tar -x -C "$dir"
-    python3 "$dir/tools/owner_install/owner_install.py" verify --root "$dir"
+shell-check:
+    git ls-files -z '*.sh' | xargs -0 shfmt -d
+    git ls-files -z '*.sh' | xargs -0 shellcheck
+    bats tests/shell
 
-# The evals (`evals/`, ADR 0067): every check that needs real model weights, each one folder with a
-# `__main__`, run warm and compared with the baseline recorded beside it. `just eval` runs them all,
-# `just eval retrieval` one. Never part of `check`: they load real models (minutes, gigabytes).
-# Reports: `backend/.eval/<name>/`. The retrieval eval loads the embedding model (~1 min); the models eval
-# (`evals/models/`) pulls what the cache misses, then checks both models on their real weights.
-[script]
-[working-directory('backend')]
-eval *names:
-    all=(); for d in evals/*/__main__.py; do d=${d%/__main__.py}; all+=("${d#evals/}"); done
-    # Words starting with "-" are flags for each eval (`just eval retrieval --floor`); the rest are eval names.
-    picked=(); flags=(); for w in {{ names }}; do case "$w" in -*) flags+=("$w");; *) picked+=("$w");; esac; done
-    [ "${#picked[@]}" -gt 0 ] || picked=("${all[@]}")
-    for n in "${picked[@]}"; do
-        [ -f "evals/$n/__main__.py" ] || { echo "eval: no eval named $n (evals: ${all[*]})" >&2; exit 2; }
-    done
-    for n in "${picked[@]}"; do
-        echo "--- eval $n" >&2
-        uv run python -m "evals.$n" --out-dir ".eval/$n" ${flags[@]+"${flags[@]}"}
-    done
+blueprint:
+    uv run --locked blueprint check --repo . --brief
 
-# Filing eval (a2kay-wl94.20): cold agents file fictional call, 1:1 and dictation material into a
-# generated vault, one isolated folder per run. Subcommands: `vault` (template), `prepare` / `batch`
-# (run folders and the prompts), `measure` (the numbers table). A person or an orchestrating agent runs
-# the prompts; no model is called here and none of it is in `check`. See evals/filing/README.md.
-[working-directory('backend')]
-eval-filing *args:
-    uv run python -m evals.filing {{ args }}
+# One source for tool versions, including callers outside mise's activation.
+[private]
+pin tool:
+    @python3 -c "import sys, tomllib; print(tomllib.load(open('.config/mise.toml', 'rb'))['tools'][sys.argv[1]])" {{ quote(tool) }}
+
+# Ignore user/system tool selections when installing this repo's exact lock.
+tools:
+    mise trust --yes .config/mise.toml
+    MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" MISE_SYSTEM_CONFIG_FILE=/nonexistent/mise/config.toml mise install --locked
+
+# Validate the console through its declared Blueprint module.
+console-check: console::check
```

### `justfile` — a2kay → shelf

Diff stat: 1 selected file/region changed, 74 insertions(+), 101 deletions(-).

```diff
--- a2kay/justfile
+++ shelf/justfile
@@ -1,116 +1,89 @@
 import '.config/blueprint/guards.just'
 
-import '.config/blueprint/workflows.just'
-
-import '.config/blueprint/node.just'
-import '.config/blueprint/images.just'
-import '.config/blueprint/generated.just'
-
-set allow-duplicate-recipes
-
-# The gate's common recipes (check, steps, guard, preset, blueprint, secrets, beads-lint, ...) are rendered into .blueprint/ by `uv run --project backend blueprint gate render`;
-# a recipe defined below replaces the rendered one of the same name.
-import '.config/blueprint/base.just'
-import '.config/blueprint/python.just'
-import '.config/blueprint/shell.just'
-
-# Definition of Done: `just check` green over the WHOLE repo -- no carve-outs (AGENTS.md §1).
+# Definition of Done: `just check` green over the WHOLE repo -- no carve-outs.
+# "Pre-existing drift" / "unrelated file" never satisfies Done. (Inherited from a2kay AGENTS.md §1.)
 #
-# The runner is just (the shelf's ADR 0023): pinned in mise.toml (the Python stack lives in
-# backend/, so there is no root pyproject to carry it), run as `just <recipe>`. Each recipe is one tool doing one job; `check` is the gate.
+# This is the reference toolchain every consumer of the shelf inherits (ADR 0004). The runner is
+# just (ADR 0023): pinned per repo as the `rust-just` dev dependency, run as `uv run just <recipe>`.
+#
+# The gate's common recipes are the blueprint's, rendered into .config/blueprint/ (ADR 0029): `uv run blueprint gate render` rewrites them and
+# `just render` fails on any difference. This file keeps only what is the shelf's own, and redefines none of the rendered recipes
+# (gate.recipe-shadowing): paths and extra steps are data in pyproject.toml `[tool.blueprint.gate]`. Consumers keep the same shape.
 #
 # No backticks anywhere in this file: `just --dry-run` evaluates them, and blueprint's
 # gate.one-command dry-runs `check` and reads this graph from `just --dump --dump-format json`.
-# Anything that needs a command's output lives inside a recipe line or a `[script]` recipe.
+# Anything that needs a command's output lives inside a shebang recipe.
 
 set shell := ["bash", "-euo", "pipefail", "-c"]
+set allow-duplicate-recipes
 
-# The gate leaves one layer out: `slow` (over 3.5 s for a stated reason, `uv run pytest -n auto -m slow`). The
-# models are fake in every test, a2kay children included (`A2KAY_FAKE_MODELS`, `backend/tests/conftest.py`),
-# so the gate needs no download; what a real model embeds is an eval (`just eval models`, ADR 0067).
+import '.config/blueprint/base.just'
+import '.config/blueprint/python.just'
 
-# The contract the web UI and the backend meet at (epic a2kay-bde0): `contract/schema.json` from the wire models, one
-# real reply per call the UI makes in `contract/samples/`, and the shipped kind names in `contract/kinds.json`. This
-# rewrites them; run it after a wire model, a shipped kind or a verb's reply changes. Running it twice changes nothing.
+# The decision records are the shelf's own to keep (any-knowledge); blueprint does not check them. Runs after the steps, before the record.
+[private]
+check-extra: adr-check
+
 [group('gate')]
-contract:
-    uv run --project backend python backend/tools/contract/contract.py
+adr-check:
+    uv run python -m any_knowledge check
 
-# A fresh clone, ready to work: the backend's locked environment, the frontend's locked packages and the commit hooks. The tools
-# themselves (uv, just, node, prek, ...) come from `mise install` first (mise.toml pins them).
-[group('setup')]
-install:
-    uv sync --project backend --locked
-    pnpm install --frozen-lockfile --dir frontend
-    pnpm --dir frontend exec playwright install chromium
-    prek install
+# Every tracked shell script passes shellcheck (pinned in .config/mise.toml), at its default severity. The name is the
+# blueprint's for this step in every repo (stack/shell).
+[arg('scope', pattern='changed|all')]
+[group('gate')]
+[script]
+scripts scope="changed":
+    command -v shellcheck >/dev/null || { echo "scripts: shellcheck is not installed -- run just tools" >&2; exit 2; }
+    list=$(mktemp); trap 'rm -f "$list"' EXIT
+    uv run python -m gate_runner changed --scope '{{ scope }}' --config .shellcheckrc '*.sh' > "$list"
+    [ -s "$list" ] || { echo "skipped scripts: no shell script changed"; exit 0; }
+    xargs -0 shellcheck < "$list"
 
-# The accessibility checkup (on demand, never in `check` or `check-all`, strategy 2026-12-11 section 4): axe-core in Chromium over the
-# UI vault (backend/tools/contract/ui_vault.py, a real a2kay on a seeded throwaway vault, fake models) and the committed frontend/dist,
-# four routes in light and dark. Writes frontend/test-results/a11y/report.md (P1 critical, P2 serious, P3 the rest, check = axe cannot
-# decide), report.json and a PNG per violating node; exits 1 on a P1 or P2. `just a11y entity` runs the states whose name contains it.
-[group('test')]
+# Every package version on origin/main has its `<name>-v<version>` tag (2026-11-09: anyllm 0.8.0 was merged and never tagged, so a consumer
+# could not pin it). A release is bump, merge, tag, so the next gate after an untagged merge is the one that stops. Offline it reads local tags.
+# The release gate's form of `scripts`: every tracked shell script, not only the changed ones.
+[group('gate')]
+scripts-all: (scripts "all")
+
+[group('gate')]
+tag-check:
+    python3 -I tools/tag_check/tag_check.py
+
+# Newer releases of every pinned dev tool, pre-releases included (constitution Article XI). Network; not part of `check`.
+version-watch *args:
+    uv run python tools/version_watch/version_watch.py {{ args }}
+
+# Per consumer repo: blueprint pin lag, exceptions, CI left over (constitution Article XI). Files only; not part of `check`.
+fleet-report *args:
+    uv run python tools/fleet_report/fleet_report.py {{ args }}
+
+# The real-launch browser gate (any-browser), deselected from the default `test`.
+# Launches each real engine against a local JS page and asserts a render. Run
+# this with SHELF_REQUIRE_BROWSER=1 (after installing Chromium: `patchright
+# install --with-deps chromium`), where a non-launching engine is a hard FAILURE
+# rather than a skip -- the one environment obligated to prove the browser starts.
+# The trailing `-m browser` overrides the pyproject `-m "not browser"` default.
+test-browser:
+    uv run pytest packages/any-browser/tests -m browser -p no:cacheprovider
+
+# The skills' eval cases (evals/<skill>/<case>/), with `claude plugin eval`. Not in `check`: live
+# runs cost money. Run from a copy without .venv and .git: plugin eval refuses a plugin dir of
+# more than 20000 entries. Extra flags pass through: `just eval --case 'audit-*'`.
 [script]
-[working-directory('frontend')]
-a11y route='.':
-    exec pnpm exec playwright test --project=a11y --grep "{{ route }}"
+eval *args:
+    set +e
+    d=$(mktemp -d)
+    rsync -a --exclude .venv --exclude .git --exclude __pycache__ --exclude '.*_cache' --exclude .hypothesis \
+        --exclude .beads --exclude evals/results --exclude .worktrees --exclude .claude/worktrees ./ "$d/" && \
+    ( cd "$d" && claude plugin eval . --trust-plugin --scaffold --allow-tools Bash Write Edit --max-cost-usd 20 {{ args }} )
+    rc=$?
+    mkdir -p evals/results && cp -R "$d/evals/results/." evals/results/ 2>/dev/null
+    rm -rf "$d"
+    exit $rc
 
-# The layout probes (T2 of the UI testing strategy): computed style and geometry in Chromium over the same UI vault, one test per
-# browser-pass defect (frontend/tests/browser/layout/). Not in `check`; `check-all` runs it as the step of the same name (its inputs are
-# never changed, so `check` skips it until T9 promotes it). `just ui-browser entity` runs the tests whose title or file contains it.
-[group('test')]
-[script]
-[working-directory('frontend')]
-ui-browser filter='.':
-    exec pnpm exec playwright test --project=browser --grep "{{ filter }}"
-
-# The one app: frontend/dist (the committed Vite build; `just frontend::build` makes it) into the backend package (tools/build_static.py;
-# no node needed), then the wheel (backend/dist/). The installed wheel serves the UI from `a2kay/ui`.
-[group('setup')]
-build:
-    python3 tools/build_static.py
-    uv build --project backend --wheel
-
-# The owner's install (the Mac): a2kay as a uv tool holding exactly the versions uv.lock pins. A bare
-# `uv tool install` resolves afresh and ignores the lock (a2kay-spf5). Run it again after each git pull;
-# `a2kay status` and the server's /healthz report when the environment differs from the lock.
-install-owner:
-    python3 tools/owner_install/owner_install.py install
-
-# The archive gate's frozen reinstall (a2kay-p0h0.100): `git archive` HEAD into a temp dir (so no .git, and
-# only committed files), reinstall it from uv.lock into a disposable venv and compare the installed
-# distributions with the lock (core/lock_drift). Never touches the owner's uv tool, vault or config.
-# Needs a uv cache or network for the locked wheels, so it is a release lane, not a `check` step.
-[script]
-archive-verify:
-    dir=$(mktemp -d); trap 'rm -rf "$dir"' EXIT
-    git archive HEAD | tar -x -C "$dir"
-    python3 "$dir/tools/owner_install/owner_install.py" verify --root "$dir"
-
-# The evals (`evals/`, ADR 0067): every check that needs real model weights, each one folder with a
-# `__main__`, run warm and compared with the baseline recorded beside it. `just eval` runs them all,
-# `just eval retrieval` one. Never part of `check`: they load real models (minutes, gigabytes).
-# Reports: `backend/.eval/<name>/`. The retrieval eval loads the embedding model (~1 min); the models eval
-# (`evals/models/`) pulls what the cache misses, then checks both models on their real weights.
-[script]
-[working-directory('backend')]
-eval *names:
-    all=(); for d in evals/*/__main__.py; do d=${d%/__main__.py}; all+=("${d#evals/}"); done
-    # Words starting with "-" are flags for each eval (`just eval retrieval --floor`); the rest are eval names.
-    picked=(); flags=(); for w in {{ names }}; do case "$w" in -*) flags+=("$w");; *) picked+=("$w");; esac; done
-    [ "${#picked[@]}" -gt 0 ] || picked=("${all[@]}")
-    for n in "${picked[@]}"; do
-        [ -f "evals/$n/__main__.py" ] || { echo "eval: no eval named $n (evals: ${all[*]})" >&2; exit 2; }
-    done
-    for n in "${picked[@]}"; do
-        echo "--- eval $n" >&2
-        uv run python -m "evals.$n" --out-dir ".eval/$n" ${flags[@]+"${flags[@]}"}
-    done
-
-# Filing eval (a2kay-wl94.20): cold agents file fictional call, 1:1 and dictation material into a
-# generated vault, one isolated folder per run. Subcommands: `vault` (template), `prepare` / `batch`
-# (run folders and the prompts), `measure` (the numbers table). A person or an orchestrating agent runs
-# the prompts; no model is called here and none of it is in `check`. See evals/filing/README.md.
-[working-directory('backend')]
-eval-filing *args:
-    uv run python -m evals.filing {{ args }}
+# regenerate the derived ontology indexes (catalog/ledger/use-cases READMEs).
+# The files are truth; the READMEs are projected (constitution I). A freshness
+# test in `just test` fails if they drift.
+catalog:
+    uv run python tools/catalog/catalog.py
```

### `pyproject.toml [init-seedable preset tables]` — a2kay → ogy

Diff stat: 1 selected file/region changed, 25 insertions(+), 56 deletions(-).

```diff
--- a2kay/backend/pyproject.toml
+++ ogy/pyproject.toml
@@ -3,30 +3,20 @@
 function = 80
 test-file = 800
 
-# ── shelf preset — declared differences from the shared reference ─────────────
-# The shelf's `pyproject.toml` IS the linter preset (resolution 0004). `just lint`
-# runs the shelf's `tools/preset_drift.py`, which fails on any difference from it that
-# is not listed here. An empty list means "identical". Every entry needs a reason:
-# divergence is a local choice made on purpose, and an undocumented one is how ten
-# repos ended up with ten rule sets.
 [tool.ruff.lint]
-# PLW1514 (unspecified-encoding) is a preview rule: `explicit-preview-rules` turns on only the preview
-# rules named in `select`, never the whole preview set.
 preview = true
-explicit-preview-rules = true
+explicit-preview-rules = true  # only PLW1514 (a shelf preset rule) is preview
 select = [
-    # The shelf's reference preset (its pyproject IS the preset — resolution 0004),
-    # adopted 2026-09-12, whole. `tools/preset_drift.py` fails the gate on any
-    # difference from it that is not declared in `[tool.shelf-preset]` below.
     # correctness & the core
+    "ASYNC401", "PLE0211", "RUF202",  # new in the shelf preset (ruff 0.17.6)
     "F",    # pyflakes — real bugs (undefined names, unused imports)
     "E", "W",  # pycodestyle
-    "PLC", "PLE", "PLR", "PLW", "PLW1514", "PLE0211",  # pylint — the useful quarter of it; PLW1514: an open() names its encoding
+    "PLC", "PLE", "PLR", "PLW", "PLW1514",  # pylint — the useful quarter of it; 1514: open() names its encoding
     "B",    # bugbear — likely-wrong constructs
     "BLE",  # no blind `except:` / `except Exception` swallowing
-    "EM",   # the exception message lives in a variable, not inline in `raise`
     "TRY",  # tryceratops — exception antipatterns
     "RSE",  # raise — no needless parens on re-raise
+    "EM",   # exception messages assigned to a var (clean tracebacks)
     "RET",  # return-branch hygiene
     "SIM",  # simplifiable constructs
     "C4",   # comprehension quality
```

### `pyproject.toml [init-seedable preset tables]` — a2kay → shelf

Diff stat: 1 selected file/region changed, 59 insertions(+), 57 deletions(-).

```diff
--- a2kay/backend/pyproject.toml
+++ shelf/pyproject.toml
@@ -1,32 +1,18 @@
-[tool.shelf-size]
-code-file = 400
-function = 80
-test-file = 800
-
-# ── shelf preset — declared differences from the shared reference ─────────────
-# The shelf's `pyproject.toml` IS the linter preset (resolution 0004). `just lint`
-# runs the shelf's `tools/preset_drift.py`, which fails on any difference from it that
-# is not listed here. An empty list means "identical". Every entry needs a reason:
-# divergence is a local choice made on purpose, and an undocumented one is how ten
-# repos ended up with ten rule sets.
 [tool.ruff.lint]
 # PLW1514 (unspecified-encoding) is a preview rule: `explicit-preview-rules` turns on only the preview
 # rules named in `select`, never the whole preview set.
 preview = true
 explicit-preview-rules = true
 select = [
-    # The shelf's reference preset (its pyproject IS the preset — resolution 0004),
-    # adopted 2026-09-12, whole. `tools/preset_drift.py` fails the gate on any
-    # difference from it that is not declared in `[tool.shelf-preset]` below.
     # correctness & the core
     "F",    # pyflakes — real bugs (undefined names, unused imports)
     "E", "W",  # pycodestyle
-    "PLC", "PLE", "PLR", "PLW", "PLW1514", "PLE0211",  # pylint — the useful quarter of it; PLW1514: an open() names its encoding
+    "PLC", "PLE", "PLR", "PLW",  # pylint — the useful quarter of it
     "B",    # bugbear — likely-wrong constructs
     "BLE",  # no blind `except:` / `except Exception` swallowing
-    "EM",   # the exception message lives in a variable, not inline in `raise`
     "TRY",  # tryceratops — exception antipatterns
     "RSE",  # raise — no needless parens on re-raise
+    "EM",   # exception messages assigned to a var (clean tracebacks)
     "RET",  # return-branch hygiene
     "SIM",  # simplifiable constructs
     "C4",   # comprehension quality
```

## .gitignore blocks

All four contain this exact 6-line Beads/Dolt block, SHA256 `7ca10f717f99d09829c77bba13df192d42d0a809e4ad4741f378546e96d0a930`:

```gitignore
# Beads / Dolt files (added by bd init)
.dolt/
*.db
.beads-credential-key
.beads/proxieddb/
```

All four also contain the exact individual patterns `.claude/worktrees/` and `.worktrees/`. Their ordering, surrounding comments and adjacent rules differ; no identical larger managed worktree block is asserted. The whole .gitignore files are therefore hand-diverged, while these shared rules are copying candidates.

## Layout evidence

a2kay and ogy both track `.config/blueprint.toml`; delegate and shelf track `docs/blueprint/blueprint.toml`. No repo tracks root `blueprint.toml`. a2kay AGENTS.md still lists root `blueprint.toml` in its layout paragraph. This is documentation drift, not the actual current layout.

The engine tolerates all three state locations, in order `.config/blueprint.toml`, `docs/blueprint/blueprint.toml`, `blueprint.toml`. This order was verified in config.py at blueprint-v0.43.0, blueprint-v0.43.4, any-agent-v0.33.0 and current shelf. Current `state()` picks the first existing candidate; `state_files()` retains all candidates so duplicate-state diagnostics can report them. Current `layout.blueprint-toml-in-config` rejects only a root file; it explicitly leaves the docs location unjudged. Thus the legacy docs location is supported and escapes that layout failure.

Source: [shelf:packages/blueprint/src/blueprint/config.py](/Users/iorlas/Workspaces/shelf/.claude/worktrees/intelligent-cray-114a61/packages/blueprint/src/blueprint/config.py) (STATE_FILES, state_files, state); [shelf:packages/blueprint/src/blueprint/concerns/layout/blueprint_toml.py](/Users/iorlas/Workspaces/shelf/.claude/worktrees/intelligent-cray-114a61/packages/blueprint/src/blueprint/concerns/layout/blueprint_toml.py) (module contract and judge); [shelf:packages/blueprint/src/blueprint/init.py](/Users/iorlas/Workspaces/shelf/.claude/worktrees/intelligent-cray-114a61/packages/blueprint/src/blueprint/init.py) (preservation, RECIPE_TARGETS, _preset_text); [shelf:packages/blueprint/src/blueprint/render.py](/Users/iorlas/Workspaces/shelf/.claude/worktrees/intelligent-cray-114a61/packages/blueprint/src/blueprint/render.py) (parts and write); [shelf:packages/blueprint/src/blueprint/agents_docs.py](/Users/iorlas/Workspaces/shelf/.claude/worktrees/intelligent-cray-114a61/packages/blueprint/src/blueprint/agents_docs.py) (header/ownership rule).

## Copying candidates versus genuinely repo-specific data

Files that every repo carries but that differ only by substitution: **none**. No differing four-repo file becomes equal under the documented repo-name/root substitutions. The universally identical files are `.codex/config.toml` (2 lines) and `.codex/hooks.json` (51 lines): 53 identical lines per repo, 212 physical lines across four repos. They are the strongest complete-file duplication candidates in this comparison.

Additional exact-copy candidates among the three rendering repos: `docs/agents/constitution.md`, `docs/agents/domain.md`, `docs/agents/editing.md`, `docs/agents/gate.md`, `docs/agents/issue-tracker.md`, `docs/agents/working-with-agents.md`, `docs/agents/writing-for-agents.md`. Delegate has none of these, so they belong to “present in some only,” not “identical in all.”

Genuinely repo-specific values visible in the diffs: Blueprint state decisions/overrides, module/edge declarations and `[agents]` paths; root justfile app/release commands; mise tool sets/pins and platform locks; gate-input exceptions and allowlists; frontend/ui/console build/lint settings; a2kay Docker/Compose config; ogy protected docs/kb paths and typos exceptions; shelf audit exceptions and corpus paths. Rendered docs and just parts combine shared prose/recipes with these values and version differences: byte divergence alone does not make their shared text genuinely repo-specific.

Concrete behavior differences: ogy `.editorconfig` chooses shell indentation 2 / switch_case_indent=true, delegate chooses 4 / false; ogy `.claude/settings.json` denies Edit/Write of /docs/kb/**/*.yml, a2kay/shelf enable a plugin marketplace, and delegate lacks those additions. Pre-commit configs are four distinct variants. These are content differences rather than repo-name substitutions.

## Full per-repo inventory and SHA256 evidence

### a2kay

| Tracked physical path / selected region | Lines | SHA256 of selected bytes | Scope/ownership |
|---|---:|---|---|
| `.claude/settings.json` | 39 | `e70b17373a8067be48f4fed6c206d05e80ce0ab759fc85ec194db74b0d61384b` | requested; repo-owned/configured |
| `.codex/config.toml` | 2 | `d37497c3278121598a663564ab38b53f658969717f78decb661ddd11c66551ea` | requested; repo-owned/configured |
| `.codex/hooks.json` | 51 | `c4221cf355ce715e49b250d02455a4f14accaf4fc133979bfedf4b1f99660d90` | requested; repo-owned/configured |
| `.config/blueprint/base.just` | 111 | `437949b0a8e33f9073dcf528d88e07b5429d0941bf6cd6b5f3fdb9bde532bddc` | renderer output |
| `.config/blueprint/generated.just` | 13 | `5e42805850f3ac2ec6eb64a69e431b8c5368610756a56b1cbdbed51dc442e46a` | renderer output |
| `.config/blueprint/guards.just` | 12 | `3683af36d309a275abc1dc0a6a52d52b23e67876db46d324aa414f49ffe91036` | renderer output |
| `.config/blueprint/images.just` | 22 | `ea5a0e7f76b8baf5c773a9efd685efb66de8f4a6fba3cab445806b8c2928ceae` | renderer output |
| `.config/blueprint/modules/frontend.just` | 89 | `34253e5829a89689db96748062ba0e9fcfb0a25d585c8902bdc644a29052a023` | renderer output |
| `.config/blueprint/node.just` | 3 | `4f53b7b831f0f18cc788fab078809bb8a4a63866377e5161c66d19dd66b7c522` | renderer output |
| `.config/blueprint/python.just` | 119 | `6b4347add55445e13e376811c59e4264dd4ceb9e43585cfa26111ba2caddb573` | renderer output |
| `.config/blueprint/shell.just` | 16 | `3dd1db023090ce51fe1d95ce520e0d859acda37ed0b2e93449fbc98cae421dae` | renderer output |
| `.config/blueprint/step-inputs.toml` | 29 | `b53225094175bbe465c5131b278821fa12bf8e0dfa664be5e36a809fe713ef8d` | renderer output |
| `.config/blueprint/workflows.just` | 11 | `f7be82d70e5d03eab5c233f47980380654502a3b3ee9d50295c2d4edfd1e648d` | renderer output |
| `.config/dclintrc.json` | 3 | `822f6ec8446562a4de9a3b1a2481af50fac01bbedc32e1963142709e5f48ec13` | requested; repo-owned/configured |
| `.config/gate-inputs.toml` | 9 | `16592df8b25cf092ab350d1ee038ec6da5067487f64eee5d8d5e8a028721dc82` | requested; repo-owned/configured |
| `.config/gitleaks.toml` | 11 | `fc5fc9a683628b27cf856a33721a884982fc1fc0dcdb3b69adbaa7ecb102c936` | requested; repo-owned/configured |
| `.config/hadolint.yaml` | 8 | `6f68f14e47261c827c7e44b2ad1eb17f4de4b8a027fa761f69a4cf2491d7ebfb` | requested; repo-owned/configured |
| `.config/hidden-files/allow.toml` | 18 | `b48d5d60ce64d8ee9ea805cf14692ff7e6bf101fd166a22ea3582a6ffb8694e3` | requested; repo-owned/configured |
| `.config/mise.lock` | 608 | `e4134969cdedd3e0cdba83b6f0fbcce1d3589bb33ad5e54a7207e1c6237fd462` | tool-generated lock/metadata |
| `.config/mise.toml` | 24 | `02febb17dd4637dbd4bbd593cd93bdb6074c12525abc094e01bbf2be8db1b2fb` | requested; repo-owned/configured |
| `.config/mise/locks/npm-dclint/3.1.0/aube-lock.yaml` | 300 | `df7c18cf3278f6b6429ccfb9adff9856c52cd190a02af69b3b37a0693d43820b` | tool-generated lock/metadata |
| `.config/mise/locks/npm-dclint/3.1.0/package.json` | 7 | `5e891cd01ba7a4b540876eefea9977dbf80cc486106edcd45b28c7a414fe8d7f` | tool-generated lock/metadata |
| `.config/pre-commit-config.yaml` | 146 | `0bb47a047903999736c5c06b84976353fc077c63baef9ac3272a62f43d1c8dca` | init copies if absent; then repo-owned |
| `.config/yamlfmt.yaml` | 5 | `dedf9d206bb5a1ebe3aa3f0143e827792082a17e8f4b87ce386d61b89f1cc82a` | requested; repo-owned/configured |
| `.gitignore` | 58 | `7a5df9c7e263bc0879e8c1f0f351f3056b3417ff30a6f0efbf154ba50d62398c` | requested; repo-owned/configured |
| `AGENTS.md — blueprint block` | 25 | `8526d2f459554a79a12769d0b45cd30a9c2bc9fe27108d5abf7519f8a2b27f68` | rendered region |
| ↳ whole tracked file SHA256 (not extra counted lines) | — | `38f5938d85c5a173dc163e5532d7751fbee3a94cd811af3eaf82bb31f395385e` | region boundary evidence |
| `backend/mod.just` | 2 | `206f3b99961cf1355793fca13635b342766b9bde2f1fe97e5122d1be12c25cfc` | module wrapper; renderer creates missing wrapper |
| `.config/blueprint.toml — state` | 126 | `bf76c245bf81e0b42b49b8a2e3e6cd232e6016f9d3cecb3690a03c20e04f469d` | human-owned state; path alias |
| `docs/adr/INDEX.md` | 130 | `4b4b7440e7e0e3ac82f1910b88211c5ab49eb9d98424beb31043eee9690dfc92` | renderer output |
| `docs/agents/architecture.md` | 35 | `6456cc667631150e90000b2048354f8ca94264dcff2d305312f072be3ff294cb` | renderer output |
| `docs/agents/compose.md` | 31 | `d64b090fbf8e7969f51fe9ab533bc3acfb5a209a710ded66cef6f89fa810f8d8` | renderer output |
| `docs/agents/constitution.md` | 50 | `4e0824bcb35e80ed8459f3a9b61830a76ddaec9bfd3dedcf6d0a75ffa68e73f1` | renderer output |
| `docs/agents/domain.md` | 38 | `12465271ce1e86cd9b8fed0520735b732a218ccf9b3da52b8735a2644646dfde` | renderer output |
| `docs/agents/editing.md` | 13 | `f72ff17a0180284e98d09d9c7670e113d14440b68b4ff26d9de706e27c1c947d` | renderer output |
| `docs/agents/gate.md` | 183 | `b4359ceb6e84762e458e3ec1fe5c177c0568f4325e924f7814127c3a0805275e` | renderer output |
| `docs/agents/health.md` | 17 | `462e055c4fcc5239de0822b1d5733ecba65d3b12b941911d2c2d5831b9a43485` | renderer output |
| `docs/agents/issue-tracker.md` | 61 | `fc498c4ec6cb1c7dc7a70dffee1e0a06b48a5f091853d951ad4d5ae6284750a7` | renderer output |
| `docs/agents/mcp.md` | 72 | `3f0917c3bed73b1b694d05239da7c57e7d7ff672d854737eba15c7e17835591b` | renderer output |
| `docs/agents/python.md` | 78 | `d5b7937828020a8d89dbb811909d9ba59bd0a2bc61a98535018f9b56e6b2a771` | renderer output |
| `docs/agents/testing.md` | 65 | `80a48b9864540bce362e39654c2ab3e6592c971d304b38831138b8f960508249` | renderer output |
| `docs/agents/working-with-agents.md` | 75 | `5603ae9b7c7b87a14ab909230bcdc4c1c68c388d40d84bd16f8e81dfbc9cd3c3` | renderer output |
| `docs/agents/writing-for-agents.md` | 30 | `824aa047e11b1bba1c85735c9e5cb76232cf5510e556b9d82cebc8d7741e4ea1` | renderer output |
| `frontend/biome.json` | 47 | `7164876f1696123799bfb6ec8cd29bbe5e3f8f74e306d66e1cb78cdc884f63f5` | requested; repo-owned/configured |
| `frontend/mod.just` | 1 | `f6143c3b361a13e3059ed4d8946dd80801e6cb725aa221e3e5ddd67f217c815c` | module wrapper; renderer creates missing wrapper |
| `justfile` | 116 | `7144fb13c106659904b85de35715f768fdd6ce8062c46dcdbe82f7e408d149c6` | repo-owned; renderer adds imports/settings |
| `backend/pyproject.toml — init-seedable preset tables` | 127 | `e02c5eecefd54e386048a9cf1b11ccbd935b2cbf2da3dbb2259f4a46194ddc9b` | seedable preset tables; provenance not inferred |
| ↳ whole tracked file SHA256 (not extra counted lines) | — | `c3029615322e812e8aacff06bee283f46c743ed496262fb3c99113cedf80c804` | region boundary evidence |

### ogy

| Tracked physical path / selected region | Lines | SHA256 of selected bytes | Scope/ownership |
|---|---:|---|---|
| `.claude/settings.json` | 34 | `09a5a056a2f801e5fc7aba0ea6ada76a0ed4b922095bd260ab6299132dac4d54` | requested; repo-owned/configured |
| `.codex/config.toml` | 2 | `d37497c3278121598a663564ab38b53f658969717f78decb661ddd11c66551ea` | requested; repo-owned/configured |
| `.codex/hooks.json` | 51 | `c4221cf355ce715e49b250d02455a4f14accaf4fc133979bfedf4b1f99660d90` | requested; repo-owned/configured |
| `.config/blind-spots/allow.toml` | 3 | `a03ce96d51009a1f8e70a59cc903b2096edb47a06b3e6fd2c31820f848527b3c` | requested; repo-owned/configured |
| `.config/blueprint/base.just` | 97 | `954c35b08b440e4c3eb3ff38bb6c04ae199244b7a37520f5c7607537c91f9dc3` | renderer output |
| `.config/blueprint/guards.just` | 7 | `a52b5d22b20eeeb8159a5663a9999218c4d0a63ff0c2df81fd3dd3781680e54c` | renderer output |
| `.config/blueprint/modules/ui.just` | 89 | `a1240e69ce4f2eefa54f709e44600066edfd95efd1bdbaffa180b83df1c85337` | renderer output |
| `.config/blueprint/node.just` | 3 | `f159bd6e6e664b1afd6805c6835b619c2a4fc87dc1752dadc2d930c9a78c1d1f` | renderer output |
| `.config/blueprint/python.just` | 93 | `8bffaadd9f95ce6d497379c5098116b21aa7cd5b7f7ce61dc1828b645c0159ee` | renderer output |
| `.config/blueprint/shell.just` | 12 | `d3cbcc175d95936ea0dc89dae90cef7bb80b58d0ff0cbe557afb3486dd819fb8` | renderer output |
| `.config/blueprint/step-inputs.toml` | 28 | `10b2030066616d00e9091790848579c6129751b13afd87edf2a2515f4f78ba4b` | renderer output |
| `.config/gate-inputs.toml` | 3 | `07cc8d02a4f1527060b162abedacb858748ae2392c927a6158552305845c370e` | requested; repo-owned/configured |
| `.config/mise.lock` | 494 | `5f89d272db066301d03545170769a11feb7077f4e4dae228ed0cf75d879cc9ac` | tool-generated lock/metadata |
| `.config/mise.toml` | 16 | `084228476a10701b15d7a25f0cc01f896ae0b286d02f646489d6d3310d54a889` | requested; repo-owned/configured |
| `.config/pre-commit-config.yaml` | 146 | `927d3c96e9bd2c19dc0723acb38ca5c27e64b84d7c728b59d46034e8db7796ac` | init copies if absent; then repo-owned |
| `.config/typos.toml` | 8 | `7d9c18b46b23beec4d707faef0953b82b26e7942b43f56fa0246675f6d83918b` | requested; repo-owned/configured |
| `.cursor/hooks.json` | 20 | `1c3fbd0df536279cb03ef76eac703b1393975600fa54be5f3c58f52ceba5d2d0` | requested; repo-owned/configured |
| `.editorconfig` | 6 | `c7da31a554ee732ff3bee058db0de2924454413fc681fcb506c578e1be6532a8` | requested; repo-owned/configured |
| `.gitignore` | 20 | `6d037130d35aa064851fcde83cb9ba3539c9d5a2ae53e0dd27c22282ced1d69c` | requested; repo-owned/configured |
| `AGENTS.md — blueprint block` | 25 | `38d1e77eeffea6939c8a827e9e08a88b47af1481fffe9739dfb5a3ad3d8fbccd` | rendered region |
| ↳ whole tracked file SHA256 (not extra counted lines) | — | `1af7d04f6c0d39f167c1e9c58abcb59c7b21014b4b19593bbe6a31af36267da9` | region boundary evidence |
| `biome.json` | 5 | `3c1bf8e2958c3cc293b930fdbb0275cf11fc826409cbffc4fb008c5f1ba17acf` | requested; repo-owned/configured |
| `.config/blueprint.toml — state` | 43 | `84214b242025c9176df5e2ceffa524f6b2d0f0279f9e4e03f506a39d31f88868` | human-owned state; path alias |
| `docs/agents/architecture.md` | 35 | `a7279041a2266a96f8d84a69e738d0ef0efa67e3ccf857278cb2eb7fbb9f47d6` | renderer output |
| `docs/agents/constitution.md` | 50 | `4e0824bcb35e80ed8459f3a9b61830a76ddaec9bfd3dedcf6d0a75ffa68e73f1` | renderer output |
| `docs/agents/domain.md` | 38 | `12465271ce1e86cd9b8fed0520735b732a218ccf9b3da52b8735a2644646dfde` | renderer output |
| `docs/agents/editing.md` | 13 | `f72ff17a0180284e98d09d9c7670e113d14440b68b4ff26d9de706e27c1c947d` | renderer output |
| `docs/agents/gate.md` | 183 | `b4359ceb6e84762e458e3ec1fe5c177c0568f4325e924f7814127c3a0805275e` | renderer output |
| `docs/agents/health.md` | 17 | `e2377bfb6c0c29a1e9b59df8ca71bcdcfacf4b9561381a2dc03658a903ebc89e` | renderer output |
| `docs/agents/issue-tracker.md` | 61 | `fc498c4ec6cb1c7dc7a70dffee1e0a06b48a5f091853d951ad4d5ae6284750a7` | renderer output |
| `docs/agents/mcp.md` | 72 | `774f88db55533395c236c07750c4da5f473734d69860c475bec170f5c722ead9` | renderer output |
| `docs/agents/python.md` | 78 | `6da195db837ffbb611c6d2150ee17d9a3f0e70574b151d8290f02a3f343e9242` | renderer output |
| `docs/agents/shell.md` | 35 | `418326be347d82f821d615f02ee3cb22f3f46c8cb1d34689f43b3d331b4a12fd` | renderer output |
| `docs/agents/testing.md` | 65 | `9f801aee556854d021f63d4819bffc98807b1b43111814d6b22fd7a8a8c34c6b` | renderer output |
| `docs/agents/working-with-agents.md` | 75 | `5603ae9b7c7b87a14ab909230bcdc4c1c68c388d40d84bd16f8e81dfbc9cd3c3` | renderer output |
| `docs/agents/writing-for-agents.md` | 30 | `824aa047e11b1bba1c85735c9e5cb76232cf5510e556b9d82cebc8d7741e4ea1` | renderer output |
| `justfile` | 90 | `eb0b8405ebc717fd08cab076636664434584f9799cd02cd001c1e8784af36402` | repo-owned; renderer adds imports/settings |
| `pyproject.toml — init-seedable preset tables` | 96 | `f9eb0db9112769fab72cb2f9da0cd9715407e27eb14a0bd331826e332a078994` | seedable preset tables; provenance not inferred |
| ↳ whole tracked file SHA256 (not extra counted lines) | — | `b611affa9f5dc638cbea4641ef9170ee96e26537356bd257592ed984f6b6b0c8` | region boundary evidence |
| `ui/biome.json` | 18 | `96217f5efb3953e400c9fb6fb4c695ca962e1a10375a2bc9eae86a57f0dac62e` | requested; repo-owned/configured |
| `ui/mod.just` | 1 | `e975cff34404a5b6c27934bc5b08b8811860704df10d52a234c21646bcaf2390` | module wrapper; renderer creates missing wrapper |

### delegate

| Tracked physical path / selected region | Lines | SHA256 of selected bytes | Scope/ownership |
|---|---:|---|---|
| `.claude/settings.json` | 28 | `ea15488601394e3f9ff46dd98c8a97e02d9022ea3ae99bf4f1279dec135b5f4e` | requested; repo-owned/configured |
| `.codex/config.toml` | 2 | `d37497c3278121598a663564ab38b53f658969717f78decb661ddd11c66551ea` | requested; repo-owned/configured |
| `.codex/hooks.json` | 51 | `c4221cf355ce715e49b250d02455a4f14accaf4fc133979bfedf4b1f99660d90` | requested; repo-owned/configured |
| `.config/hidden-files/allow.toml` | 3 | `02522ea3518740799058df2df1eb2b7e8086ebeff7be633da0af5af91d339a2b` | requested; repo-owned/configured |
| `.config/mise.lock` | 630 | `1036f06658f75f4af2d544b06fee6ce11f803593f548b2a5c826ce238c32be2d` | tool-generated lock/metadata |
| `.config/mise.toml` | 26 | `fa35cb41928b349754947cd216227a835c803f21b4bb7e0fa523d4e9c2fa749f` | requested; repo-owned/configured |
| `.config/mise/locks/npm-biomejs-biome/2.6.11/aube-lock.yaml` | 129 | `7fc7948faadcd60a30fbe3bd2616a5d4c12219f0456e53ddfd1657427ea8482c` | tool-generated lock/metadata |
| `.config/mise/locks/npm-biomejs-biome/2.6.11/package.json` | 7 | `1ade6ad739069ce51bb3e9597c08e09587dff6c6e55e1f5105c173ff805ed633` | tool-generated lock/metadata |
| `.config/mise/locks/npm-dependency-cruiser/18.9.1/aube-lock.yaml` | 341 | `a776525e55b7239fecab6795ffde31db15244de189f30e467330dad35aacf4d4` | tool-generated lock/metadata |
| `.config/mise/locks/npm-dependency-cruiser/18.9.1/package.json` | 7 | `74e7fc577a2921e772911442fdfe8537bf1539e96c8bc3b5f4b146d4ba94c97b` | tool-generated lock/metadata |
| `.config/mise/locks/npm-knip/6.55.0/aube-lock.yaml` | 611 | `9f5d8064fad88814b5c53622033153bf2a1d54a53ba96198b7a445f7c257d423` | tool-generated lock/metadata |
| `.config/mise/locks/npm-knip/6.55.0/package.json` | 7 | `5d3fbb6d5ab65daae5298d5ba666313172ce350af98dce9a810839629986a977` | tool-generated lock/metadata |
| `.config/mise/locks/npm-typescript/7.0.2/aube-lock.yaml` | 225 | `3d06b3b23564c68cdad7815c356edb1506fab1c42bfb8c54234134fd9650ec17` | tool-generated lock/metadata |
| `.config/mise/locks/npm-typescript/7.0.2/package.json` | 7 | `ffa91ce5cd1127c1e4a5ee36d638eece1e51a264da2dd09e5d01b603b08130fb` | tool-generated lock/metadata |
| `.config/mise/locks/npm-vite/8.4.2/aube-lock.yaml` | 461 | `1d6e45ee41cb899ae5ad4851b0485b276d013b558d34546fe971ae6884d4297c` | tool-generated lock/metadata |
| `.config/mise/locks/npm-vite/8.4.2/package.json` | 7 | `936c6fd9bef6ca2c89aaee30c1bf489cfcbb8d71906d463c7707b59da840a50d` | tool-generated lock/metadata |
| `.config/mise/locks/npm-vitest/5.1.2/aube-lock.yaml` | 650 | `b4dcfb0950044ce9ac18c7397f8fc2b8a6b12463b3f805e7843cbbfd5054eaa1` | tool-generated lock/metadata |
| `.config/mise/locks/npm-vitest/5.1.2/package.json` | 7 | `9d52d97fd9a48a3e265f9e4c85f48124fc1b9577f448db555e24c604d6ea3356` | tool-generated lock/metadata |
| `.config/mise/locks/pipx-import-linter/2.15/pyproject.toml` | 5 | `7480d8f5dbb9e5350f85066743a9ec1406ed984f085d710b41adad113f8a0daf` | tool-generated lock/metadata |
| `.config/mise/locks/pipx-import-linter/2.15/uv.lock` | 431 | `e9f84367c8eb293416201e13be7dded7d022681fde786d784ebfed6c56d255f6` | tool-generated lock/metadata |
| `.config/mise/locks/pipx-pyrefly/1.4.0/pyproject.toml` | 5 | `66e052bbfd4bdd3d4c23beb74e557cf6a833c2fff595b3da2b3a119e5b8aa8f0` | tool-generated lock/metadata |
| `.config/mise/locks/pipx-pyrefly/1.4.0/uv.lock` | 36 | `ef9e2899856ca3f6c41408d3e355b9bca06ae75ab4949563e440176f21f33b1c` | tool-generated lock/metadata |
| `.config/pre-commit-config.yaml` | 118 | `2b71d1a601980595d66473015b915a8cadd16069446916c227208ddb1a0f3ab1` | init copies if absent; then repo-owned |
| `.editorconfig` | 6 | `68c7e3fca3d767cc7be4fdd77effd0e675cab1d2cc82362a008eca77adba6059` | requested; repo-owned/configured |
| `.gitignore` | 28 | `184ae4a5f0ab8d4bdab2610d1eb70c5bf0b451b5473ed70bd0e92f9ce90d20e6` | requested; repo-owned/configured |
| `docs/blueprint/blueprint.toml — state` | 89 | `1c897c9718c0601b6476744eaebb1fdcc9a39406378a01cefdfc39150254848e` | human-owned state; path alias |
| `console/biome.json` | 38 | `743e5dc859ae7ad425ab58aa6ecbc849f39abeaf60acade3798938886d84c725` | requested; repo-owned/configured |
| `console/mod.just` | 18 | `fab1497e1cc4a771753b6282cba082df83c14fdec8e0d3c129b6d13eb4ec784e` | module wrapper; renderer creates missing wrapper |
| `justfile` | 68 | `561ab0e998017449a5a9a84d2b475d8f687c2631a214fdf6b8fcf1246e0b139b` | repo-owned; renderer adds imports/settings |

### shelf

| Tracked physical path / selected region | Lines | SHA256 of selected bytes | Scope/ownership |
|---|---:|---|---|
| `.claude/settings.json` | 39 | `e70b17373a8067be48f4fed6c206d05e80ce0ab759fc85ec194db74b0d61384b` | requested; repo-owned/configured |
| `.codex/config.toml` | 2 | `d37497c3278121598a663564ab38b53f658969717f78decb661ddd11c66551ea` | requested; repo-owned/configured |
| `.codex/hooks.json` | 51 | `c4221cf355ce715e49b250d02455a4f14accaf4fc133979bfedf4b1f99660d90` | requested; repo-owned/configured |
| `.config/blueprint/base.just` | 110 | `d2fbc46a5e65f035da423e17fe4c11beaac62ef263587c9ce93c050a3e3315f6` | renderer output |
| `.config/blueprint/guards.just` | 12 | `07c055d1dbbbcea79e1183bf59d140778dd8a94def7368a5059613dca3889b7e` | renderer output |
| `.config/blueprint/python.just` | 105 | `22cd90fcfb75ba9328889d15596483076bb2b789c0d8d1b4e678f225a8381b98` | renderer output |
| `.config/blueprint/step-inputs.toml` | 20 | `1e31a39cc153292261bda9e580231c587706696648509bb2518e5075f0dbc2bd` | renderer output |
| `.config/corpus-diff/corpus.toml` | 10 | `406d760b2b5b6491944f868e70f5e71d9d52bf6f7bafe098f9123452c36da5c6` | requested; repo-owned/configured |
| `.config/dep-audit/exceptions.toml` | 115 | `3a972e641686209692ef6a835b7d897fdc142c4a015538c1c4717df4ce085596` | requested; repo-owned/configured |
| `.config/gate-inputs.toml` | 9 | `9f2fe83e2b9aee2b381f94fbe072ecc45121dd606124a4c77561780103d2d045` | requested; repo-owned/configured |
| `.config/gitleaks.toml` | 11 | `d7d501053ce39ae8b796dc477d869a37869c2e72d1c9fc8db4de6affb190ab43` | requested; repo-owned/configured |
| `.config/hidden-files/allow.toml` | 12 | `15bd8f255164c836408f71e15bd692cc6124485cc5e4d96ab2fa14412eb79b55` | requested; repo-owned/configured |
| `.config/mise.lock` | 3083 | `9ce89e5012aee3ab4317c4d7d7f6619415bfcda99f8423e1df0c64e692991f33` | tool-generated lock/metadata |
| `.config/mise.toml` | 15 | `e99e061be43cb543a344296a1615cdb8875a0cfb64cf4d0c8128ef4a451e6c02` | requested; repo-owned/configured |
| `.config/pre-commit-config.yaml` | 95 | `1246e6968208a87edc59025af1ac6b4bf558620eda69f9a870bed6f8c948c9b6` | init copies if absent; then repo-owned |
| `.config/stdlib-shadow/allow.toml` | 4 | `95daf38ce85b1fb2dd71207f693868aa9447bd64aa0bfd7426590c4497c06486` | requested; repo-owned/configured |
| `.config/tag-check/allow.toml` | 7 | `b145c7cb56de49d9a479f7b1b0d5d367edd2739bcf4ba1d99030e6d8fbb1e8ed` | requested; repo-owned/configured |
| `.gitignore` | 32 | `0604f52b2121ee2da25124212d02e3723292e138cee0790c7caf66b208c62963` | requested; repo-owned/configured |
| `AGENTS.md — blueprint block` | 23 | `5d307fd210f2fa9ca2edf4e4cb20c620631103050ed6041a3b960cf535d9fd69` | rendered region |
| ↳ whole tracked file SHA256 (not extra counted lines) | — | `4e9e06edf02a70966477741dc841fe352631526e7890d83398567460717ef301` | region boundary evidence |
| `docs/blueprint/blueprint.toml — state` | 37 | `b46d5a5d72d61506fe39556caebc1222eddf3b4db006e9ec51794066169fd143` | human-owned state; path alias |
| `docs/adr/INDEX.md` | 72 | `4edbc4dd05488ab4585dc985cf4ef21109b197fa197fd64d7ddd7b9470b594e9` | renderer output |
| `docs/agents/architecture.md` | 35 | `37cf35d695318112a045147e7c83621781acf5f5898fec021792881d361a2893` | renderer output |
| `docs/agents/constitution.md` | 50 | `4e0824bcb35e80ed8459f3a9b61830a76ddaec9bfd3dedcf6d0a75ffa68e73f1` | renderer output |
| `docs/agents/domain.md` | 38 | `12465271ce1e86cd9b8fed0520735b732a218ccf9b3da52b8735a2644646dfde` | renderer output |
| `docs/agents/editing.md` | 13 | `f72ff17a0180284e98d09d9c7670e113d14440b68b4ff26d9de706e27c1c947d` | renderer output |
| `docs/agents/gate.md` | 183 | `b4359ceb6e84762e458e3ec1fe5c177c0568f4325e924f7814127c3a0805275e` | renderer output |
| `docs/agents/health.md` | 17 | `d1023a044325818204259f835ae6b18df09bea9574e221cd06baf35fb768e7f5` | renderer output |
| `docs/agents/issue-tracker.md` | 61 | `fc498c4ec6cb1c7dc7a70dffee1e0a06b48a5f091853d951ad4d5ae6284750a7` | renderer output |
| `docs/agents/python.md` | 78 | `6208ebda4557043090193357097dafa327ccc2ecf9d2edeeb11c7a6003eb6824` | renderer output |
| `docs/agents/testing.md` | 65 | `da22fc30404ac3f4446e79c2972d75e99f15a81c9c93375565d78304ad089b8f` | renderer output |
| `docs/agents/working-with-agents.md` | 75 | `5603ae9b7c7b87a14ab909230bcdc4c1c68c388d40d84bd16f8e81dfbc9cd3c3` | renderer output |
| `docs/agents/writing-for-agents.md` | 30 | `824aa047e11b1bba1c85735c9e5cb76232cf5510e556b9d82cebc8d7741e4ea1` | renderer output |
| `justfile` | 89 | `9ed92755fffc9dabcbcf1f693d5ad37a9b1f6b25972fbb5aff9bff271499987b` | repo-owned; renderer adds imports/settings |
| `pyproject.toml — init-seedable preset tables` | 129 | `50517a701cbad26adcf90dc58a7f2d285c4abd1a69d246d74a449eceb931997f` | seedable preset tables; provenance not inferred |
| ↳ whole tracked file SHA256 (not extra counted lines) | — | `7137fcc5381d56c37be7d234514665efbe7f2c507c837ec8b6cb51ab959a67af` | region boundary evidence |

## Validation

- a2kay: 0 selected tracked paths differ from HEAD in the working tree; 0 selected paths have staged differences. Inventory membership was checked against git ls-files; all selected SHA256 digests were computed from local bytes.
- ogy: 0 selected tracked paths differ from HEAD in the working tree; 0 selected paths have staged differences. Inventory membership was checked against git ls-files; all selected SHA256 digests were computed from local bytes.
- delegate: 0 selected tracked paths differ from HEAD in the working tree; 0 selected paths have staged differences. Inventory membership was checked against git ls-files; all selected SHA256 digests were computed from local bytes.
- shelf: 0 selected tracked paths differ from HEAD in the working tree; 0 selected paths have staged differences. Inventory membership was checked against git ls-files; all selected SHA256 digests were computed from local bytes.
