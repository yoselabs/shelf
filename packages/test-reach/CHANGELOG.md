# Changelog

## Unreleased

- Fix: a loaded module whose `__path__` cannot be listed (`torch.classes`) no longer fails a measured run.

- Remove namespace packages loaded from a measured repo, keeping later import-graph checks isolated.

- `record`, `drift`, `save`, `load`, `to_file_map`, `python -m test_reach`: reach per test file, recorded and diffed to flag a widening (shelf-0huw).

## 0.1.0

- `run`, `Reach`, `union`: per-test-call coverage mapped to qualified functions through py-symbols. Promoted from ogy's locate module.
