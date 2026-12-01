# Structure report

> **Static, an upper bound.** Every number here comes from static import statements (lazy and TYPE_CHECKING imports included; importlib, string plugin names and files loaded by path are invisible). Static closure is an upper bound on what runs, never a test-selection key: measure reach by coverage before using any of it to choose tests. Slice names and layers are the folder structure, not a judgement.

Packages: tools · schema 1 · 45 modules · 0 import statements · 0 test files scanned (basis: static)

| clot | found |
|---|---|
| cycles between modules | 0 |
| cycles between folders (units under one parent) | 0 |
| fan-in hubs | 0 |
| flat prefix groups (subpackage candidates) | 1 |
| composition roots | 0 |
| drafted import-linter contracts with offenders | 0 |

## Flat prefix groups

- `tools.tests.test_*`: 19 modules → candidate package `tools.tests.test`
