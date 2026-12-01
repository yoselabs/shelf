# Structure report

> **Static, an upper bound.** Every number here comes from static import statements (lazy and TYPE_CHECKING imports included; importlib, string plugin names and files loaded by path are invisible). Static closure is an upper bound on what runs, never a test-selection key: measure reach by coverage before using any of it to choose tests. Slice names and layers are the folder structure, not a judgement.

Packages: tools · schema 1 · 96 modules · 4 import statements · 1 test files scanned (basis: static)

| clot | found |
|---|---|
| cycles between modules | 0 |
| cycles between folders (units under one parent) | 0 |
| fan-in hubs | 0 |
| flat prefix groups (subpackage candidates) | 4 |
| composition roots | 0 |
| drafted import-linter contracts with offenders | 1 |

## Flat prefix groups

- `tools.check_*`: 11 modules → candidate package `tools.check`
- `tools.gate_*`: 4 modules → candidate package `tools.gate`
- `tools.tests.test_*`: 49 modules → candidate package `tools.tests.test`
- `tools.unity_*`: 7 modules → candidate package `tools.unity`

## Drafted contracts

- `independence` over `tools`: 3 imports flagged
