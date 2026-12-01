# Structure report

> **Static, an upper bound.** Every number here comes from static import statements (lazy and TYPE_CHECKING imports included; importlib, string plugin names and files loaded by path are invisible). Static closure is an upper bound on what runs, never a test-selection key: measure reach by coverage before using any of it to choose tests. Slice names and layers are the folder structure, not a judgement.

Packages: a2web · schema 1 · 149 modules · 628 import statements · 250 test files scanned (basis: static)

| clot | found |
|---|---|
| cycles between modules | 1 |
| cycles between folders (units under one parent) | 4 |
| fan-in hubs | 12 |
| flat prefix groups (subpackage candidates) | 0 |
| composition roots | 1 |
| drafted import-linter contracts with offenders | 16 |

## Cycles between folders

- `a2web`: 6 units (cluster, 69 statements): `a2web.actions`, `a2web.domain`, `a2web.fetcher`, `a2web.fetcher_response`, `a2web.sites`, `a2web.tiers`
- `a2web.fetcher`: 3 units (cluster, 8 statements): `a2web.fetcher.answer`, `a2web.fetcher.comprehension`, `a2web.fetcher.retrieval`
- `a2web`: 2 units (mutual, 4 statements): `a2web._manifests`, `a2web.llm_eval`
- `a2web.fetcher.retrieval`: 2 units (mutual, 3 statements): `a2web.fetcher.retrieval.escalate`, `a2web.fetcher.retrieval.tier_walk`

## Cycles between modules

- 51 modules (cluster): `a2web.actions`, `a2web.actions.empty`, `a2web.actions.playbook`, `a2web.domain`, `a2web.fetcher`, `a2web.fetcher.answer.digest` …

## Fan-in hubs

- `a2web.settings`: imported by 14 sibling units (imports 0)
- `a2web.log`: imported by 12 sibling units (imports 0)
- `a2web.packages`: imported by 12 sibling units (imports 0)
- `a2web.models`: imported by 11 sibling units (imports 3)
- `a2web.sites._common`: imported by 10 sibling units (imports 0)
- `a2web.sites.hooks`: imported by 10 sibling units (imports 0)
- `a2web.cache`: imported by 7 sibling units (imports 0)
- `a2web.fetcher.context`: imported by 6 sibling units (imports 0)
- `a2web.sites`: imported by 6 sibling units (imports 11)
- `a2web.state`: imported by 6 sibling units (imports 6)
- … and 2 more (see the JSON)

## Composition roots

- `a2web.fetcher`: reaches 4 units of `a2web.packages`; 49 test files import it

## Drafted contracts

- `independence` over `a2web`: 426 imports flagged
- `independence` over `a2web.fetcher`: 52 imports flagged
- `layers` over `a2web`: 39 imports flagged
- `independence` over `a2web.sites`: 21 imports flagged
- `independence` over `a2web.llm_eval`: 15 imports flagged
- `independence` over `a2web.fetcher.retrieval`: 10 imports flagged
- `independence` over `a2web.packages.llm_extract`: 7 imports flagged
- `independence` over `a2web.fetcher.retrieval.escalate`: 5 imports flagged
- `independence` over `a2web.fetcher.answer`: 3 imports flagged
- `independence` over `a2web.actions`: 2 imports flagged
- … and 6 more (see the JSON)
