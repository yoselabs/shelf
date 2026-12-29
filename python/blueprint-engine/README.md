# blueprint-engine

A meta-package: one dependency that brings the whole blueprint engine (`blueprint`, `gate-runner`, `gate-runner-python`, `any-knowledge`
and the shelf packages they run), so a consumer's engine project names one rev instead of thirteen.

**Default view:** none; the package has no code, `uv sync` of a project that depends on it installs the engine.

**Opt-ins:** none.

## Use

An engine project (`.config/blueprint/engine/pyproject.toml` in a consumer) is two lines: `dependencies = ["blueprint-engine"]` and
`[tool.uv.sources] blueprint-engine = { git = "...", subdirectory = "packages/blueprint-engine", rev = "<tag>" }`.

A package the engine starts to run is added to this package's `dependencies`, never to the consumer
(`python/tests/test_engine_declares_its_closure.py` fails until it is).
