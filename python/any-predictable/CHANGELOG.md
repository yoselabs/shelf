# Changelog

## Unreleased

- Source, property-test and closed-set scans follow uv workspace members, including workspaces whose packages are direct children.

- `any-predictable` 0.1.0: finders P1..P7, `hypothesis_tested` (resolves `given` through imports; `pytest_bdd.given` does not count), `rule()` and the hint text (shelf-i8bj).
- `exhaustive_rule`, `check_exhaustive`, `scan`, `build_facts`, `Finding`, `ClosedSet`, `FIX`: a branch on a closed set (Enum, Literal alias, tagged union of dataclasses) that pyrefly does not force to be exhaustive, in four forms (`membership`, `chain`, `table`, `value`), each finding with a hint an AI can act on (shelf-86fo).
