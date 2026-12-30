# Changelog

## Unreleased

- Use the repo CPU limit for the real pytest-fixture scenario, removing its marker-specific ceiling.

- Fix: a loaded module whose `__path__` cannot be listed (`torch.classes`) no longer fails a measured run.
- `python -m test_reach impact PACKAGE SOURCE[::FUNCTION]`: derive tests that go or change with a feature, grouped by test file, plus unexecuted source and tests with no in-process reach. Shared core is code reached by more than 25% of test cases; real/fake/results siblings form one feature. Collection errors stop the report; failed tests exit 1.
- `Reach.files` now includes call-phase module-level execution without an executed function.

- Remove namespace packages loaded from a measured repo, keeping later import-graph checks isolated.

- `record`, `drift`, `save`, `load`, `to_file_map`, `python -m test_reach`: reach per test file, recorded and diffed to flag a widening (shelf-0huw).

## 0.1.0

- `run`, `Reach`, `union`: per-test-call coverage mapped to qualified functions through py-symbols. Promoted from ogy's locate module.
