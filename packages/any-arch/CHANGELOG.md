# Changelog

## Unreleased

- Default scans derive package ownership from uv workspace members; `{member}` in a scope expands to those directories.

## 0.2.0

- `any_arch.finders`: `repeated_literals(min_repeats=3)` (a string spelled 3+ times in one file; key `path::repr`), `enum_value_access(codecs=())` (`.value` read off an enum or an unresolvable receiver outside the codec globs; key `path|symbol|receiver|occurrence`), `imports_of(*modules)`, `calls_of(*names)`: ready finders for `Rule(find=...)`, carried over from task-loop's `tests/rules`.
- `Corpus`, `Source.corpus`: every file of one scan, so a finder can read facts from other files (an enum class defined elsewhere). Additive; a `Source` built by hand gets an empty one.

- `Row.until`, `rows(..., until=)`, `Rule.debt_until`, `check(..., today=)`: a row covers its key through its last day, then `check` fails it as `expired`; a `debt:` row without a date (its own or its rule's) fails as `undated`.

## 0.1.0

- `Rule`, `Row`, `rows`, `check`, `plant`, `debt`, `debt_text`, `Source`, `Hit`, and `python -m any_arch` (the debt report): the shared scaffold of a repo-wide architecture test, extracted from the shelf's `tests/test_arch_*.py`.
