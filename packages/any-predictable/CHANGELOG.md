# Changelog

## Unreleased

- `exhaustive_rule`, `check_exhaustive`, `scan`, `build_facts`, `Finding`, `ClosedSet`, `FIX`: a branch on a closed set (Enum, Literal alias, tagged union of dataclasses) that pyrefly does not force to be exhaustive, in four forms (`membership`, `chain`, `table`, `value`), each finding with a hint an AI can act on (shelf-86fo).
