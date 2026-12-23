# One rev for the engine project (shelf-nbmm.221.33)

Date: 2026-12-23. Question: how does a consumer's engine project (`.config/blueprint/engine/pyproject.toml`, own lock) resolve the
whole `blueprint-engine` closure from one git rev?

## Answer

It already does. uv resolves a git package's `workspace = true` siblings at the parent's own URL and ref, as
`packages/blueprint/src/blueprint/shelf_sources.toml` already says. The limit recorded in PR 600 and in the engine spike is false.
Nothing to generate: apply needs no per-package source list, no `override-dependencies`, no wheel index.

```toml
[project]
dependencies = ["blueprint-engine"]

[tool.uv.sources]
blueprint-engine = { git = "https://github.com/yoselabs/shelf", subdirectory = "packages/blueprint-engine", tag = "<tag>" }
```

A bump edits `tag`, then `uv lock`. No `blueprint-engine` version has this in a release tag yet: the first consumer needs one.

## Evidence (scratch consumer, uv 0.13.13, CPython 3.12, macOS arm64)

The engine closure is 14 shelf packages (the lock counts 15 with the consumer) and no third-party package.

| probe | result |
|---|---|
| GitHub remote, `rev = 810d83f4`, empty cache | `uv lock` 9.0 s (8.3 s resolve); all 14 at `810d83f4`; `uv sync --locked` installs a working `blueprint` command |
| local `file://` clone, empty cache | lock 23.5 s, sync 7.7 s (machine under other load) |
| one-line bump to a second tag | all 14 move to the new commit, lock 3.8 s |
| `uv lock --check --offline` after the lock | passes, 0.04 s |
| uv 0.5.0 and 0.8.0, `rev =` | lock resolves |
| a second source for `any-knowledge` at another tag | refused: "Requirements contain conflicting URLs" |
| no meta-package: four direct dependencies, four sources (the spike's shape) | resolves the closure |

Guard: `packages/blueprint-engine/tests/test_engine_resolves_from_one_rev.py`.

Rule for the engine project: one shelf source. A second shelf source at another tag or URL spelling fails the lock.

## Left open

- `blueprint-engine` could now declare only its roots (the rest follows). Kept as the full closure: it works and was not asked.
- Not tried: a second real consumer; an engine folder inside a consumer that has a uv workspace root above it (uv may join it to that
  workspace).
- ADR 0018 and 0024 text waits for the migration, as the spike says.
