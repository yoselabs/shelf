# coupling-report

Python-only import-coupling report. Formerly `any-structure` (renamed 2026-12-01, never tagged under that name).

**Find the structure clots of a Python code base with a measurement, not an opinion.** One grimp import graph in, one versioned
JSON report out (plus a short Markdown summary): import cycles between modules and between folders, fan-in hubs, flat prefix groups
that want to be subpackages, composition roots with the test files importing them, and the exact import lines a drafted
import-linter `independence` or `layers` contract would flag. Read-only: nothing is imported or run.

Default view: the Markdown summary on stdout (static caveat first, then the ten biggest items per section); the full detail is the JSON.
Opt-ins: `coupling-report report-json ...` for the full JSON on stdout, `--out DIR` to write both files, `--package A,B` and `--tests DIR` to pick what is analysed.

```bash
coupling-report report backend/src --package a2kay --out docs/research/a2kay-structure
coupling-report catalog          # the anti-patterns as data
```

```python
from coupling_report import build_report, render_markdown

report = build_report([Path("backend/src")], ["a2kay"])   # tests default to python/tests/ beside or inside each root
print(render_markdown(report))
```

## What it measures, and what it does not

- **Static only.** Every section and number carries `basis: static`. A static import edge counts lazy (function-local) and
  `TYPE_CHECKING` imports; `importlib`, string plugin names and files loaded by path are invisible. Static closure is an **upper bound**
  on what runs, never a test-selection key: measure reach by coverage before choosing tests.
- **Units, not opinions.** Under each package, a *unit* is one direct child (a module or a subpackage); the flat modules of a prefix
  group are one unit `parent.prefix_*`. Slices are the folder structure, never a hand-drawn grouping.
- **The `layers` order is a heuristic** (inside a cycle the least-imported unit goes on top); the minimal set of imports to cut is not computed.
- The report has no timestamp: the same code base gives the same bytes, so two reports diff.

| section | finds | threshold (earned from the a2kay slice map) |
|---|---|---|
| `module_cycles`, `folder_cycles` | strongly connected components of two or more modules, or of units under one parent | mutual pair = 2 units; cluster = 3 or more |
| `hubs` | a unit imported by many sibling units | fan-in 5 |
| `prefix_groups` | flat modules sharing a name prefix, candidates for a subpackage (import-linter's `independence` rejects `pkg.history_*`) | 3 modules |
| `composition_roots` | a module importing many units of one other layer, with the test files that import it | 4 units |
| `contracts` | per folder: the import lines `independence` flags (every cross-unit import) and a `layers` draft's upward imports | none |

`ANTIPATTERNS` (`coupling-report catalog`) holds, per pattern: id, detector, threshold, remedy and `seen_in` evidence from
`docs/research/a2kay-slice-map.md`. Only patterns seen there are listed; a new one needs its own evidence first.

## Guarding an import-linter config

import-linter stays the checker; these two keep its config honest.

- `slice_contracts(root, package, config_text, *, source="src", max_depth=2) -> str`: one `protected` contract per folder (private modules importable only from inside the folder; `api.py` and `__init__` are the door), written into a managed region (`# BEGIN/END GENERATED FOLDER CONTRACTS`). Text outside it and the reviewed `ignore_imports` of an existing contract survive; no exception is ever invented from the source. A folder deeper than `max_depth` raises `ValueError`. Test it by asserting `slice_contracts(...) == committed_text`.
- `check_ceiling(config_text, approved)`: the config's `ignore_imports` may be removed, never added; `approved` (contract section -> `{(importer, imported)}`) is the reviewed census in your test and must shrink in the same change. Wildcards and edges in `[DEFAULT]` fail. `check_strict(config_text)`: each exception-bearing contract sets its own `unmatched_ignore_alerting` (`unmatched_ignore_imports_alerting` for `protected`) to `error`. `exception_lists(config_text)` is the parsed census.
