# The just rows on a2kay (shelf-sxo1, 2026-12-04)

The `gate.just-*` rows run read-only over a2kay's tree. a2web was skipped on the owner's instruction (2026-12-04: "forget about a2web, much later").
The fixture `packages/blueprint/tests/test_a2kay_layout.py` renders the a2kay layout (backend/ + frontend/ modules, images, workflows) fresh.
Its `just --dry-run check` resolves, and no just row fails on it.

| finding | verdict | action |
|---|---|---|
| `evals/` comment path unresolved (recipe has `working-directory`) | row false positive | fixed: comment-paths resolves against the recipe's `working-directory`; red test added |
| SC2043 on a variadic `for w in {{ names }}` loop | row false positive | fixed: shellcheck row ignores SC2043 and SC2050; red test added |
| SC2016 on `--exempt ghcr.io/org/app:${IMAGE_TAG:?` in the images step | row false positive | fixed: the renderer writes `# shellcheck disable=SC2016` above the line when a flag holds `$`; red test added |
| `tests/conftest.py` in a comment, real path `backend/tests/conftest.py` | true finding | a2kay's to fix (comment drift) |
| shebang recipes, flat `ui-*`, no `set minimum-version` | true finding | a2kay's `.config/blueprint/*.just` come from blueprint 0.27: re-render with the current one (the fixture proves a fresh render passes) |
| backend/ and frontend/ hold code, no `[[module]]` | true finding | a2kay declares the modules |
| own recipes `archive-verify`, `eval` fail quoting/script rows | true finding | a2kay's own recipes: quote the parameters |

Nothing was changed in a2kay.
