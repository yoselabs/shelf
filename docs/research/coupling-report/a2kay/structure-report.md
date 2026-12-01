# Structure report

> **Static, an upper bound.** Every number here comes from static import statements (lazy and TYPE_CHECKING imports included; importlib, string plugin names and files loaded by path are invisible). Static closure is an upper bound on what runs, never a test-selection key: measure reach by coverage before using any of it to choose tests. Slice names and layers are the folder structure, not a judgement.

Packages: a2kay · schema 1 · 225 modules · 1129 import statements · 394 test files scanned (basis: static)

| clot | found |
|---|---|
| cycles between modules | 7 |
| cycles between folders (units under one parent) | 11 |
| fan-in hubs | 14 |
| flat prefix groups (subpackage candidates) | 9 |
| composition roots | 13 |
| drafted import-linter contracts with offenders | 20 |

## Cycles between folders

- `a2kay.services`: 12 units (cluster, 50 statements): `a2kay.services.action_source`, `a2kay.services.addressing`, `a2kay.services.effective_trust`, `a2kay.services.entity_*`, `a2kay.services.files`, `a2kay.services.graph_*`, `a2kay.services.indexes`, `a2kay.services.link_resolution`, `a2kay.services.ontology_store`, `a2kay.services.query_filter`, `a2kay.services.suggest`, `a2kay.services.validation`
- `a2kay`: 3 units (cluster, 9 statements): `a2kay.app`, `a2kay.bootstrap`, `a2kay.jobsdk`
- `a2kay.core`: 3 units (cluster, 3 statements): `a2kay.core.entity`, `a2kay.core.typed_errors`, `a2kay.core.uri`
- `a2kay.core`: 3 units (cluster, 7 statements): `a2kay.core.field_*`, `a2kay.core.link`, `a2kay.core.schema`
- `a2kay`: 2 units (mutual, 2 statements): `a2kay.cli`, `a2kay.serve`
- `a2kay.routers`: 2 units (mutual, 2 statements): `a2kay.routers.entity_*`, `a2kay.routers.read_batch`
- `a2kay.services`: 2 units (mutual, 4 statements): `a2kay.services.content_checks`, `a2kay.services.excerpts`
- `a2kay.services`: 2 units (mutual, 2 statements): `a2kay.services.jobs`, `a2kay.services.llm`
- `a2kay.services.jobs`: 2 units (mutual, 2 statements): `a2kay.services.jobs.history`, `a2kay.services.jobs.runner`
- `a2kay.services.search`: 2 units (mutual, 2 statements): `a2kay.services.search.fuzzy`, `a2kay.services.search.index`
- … and 1 more (see the JSON)

## Cycles between modules

- 3 modules (cluster): `a2kay.core.entity`, `a2kay.core.typed_errors`, `a2kay.core.uri`
- 2 modules (mutual): `a2kay.cli.verbs`, `a2kay.serve`
- 2 modules (mutual): `a2kay.services.content_checks`, `a2kay.services.excerpts`
- 2 modules (mutual): `a2kay.services.jobs.history`, `a2kay.services.jobs.runner`
- 2 modules (mutual): `a2kay.services.ontology_store`, `a2kay.services.query_filter`
- 2 modules (mutual): `a2kay.services.search.fuzzy`, `a2kay.services.search.index`
- 2 modules (mutual): `a2kay.services.search.model_cache`, `a2kay.services.search.rerank`

## Fan-in hubs

- `a2kay.services.graph_*`: imported by 22 sibling units (imports 2)
- `a2kay.core.typed_errors`: imported by 14 sibling units (imports 1)
- `a2kay.core`: imported by 12 sibling units (imports 0)
- `a2kay.services`: imported by 10 sibling units (imports 3)
- `a2kay.services.files`: imported by 10 sibling units (imports 9)
- `a2kay.core.schema`: imported by 8 sibling units (imports 3)
- `a2kay.services.content_checks`: imported by 8 sibling units (imports 2)
- `a2kay.services.ontology_store`: imported by 7 sibling units (imports 1)
- `a2kay.transport`: imported by 7 sibling units (imports 1)
- `a2kay.routers._base`: imported by 6 sibling units (imports 0)
- … and 4 more (see the JSON)

## Flat prefix groups

- `a2kay.core.call_*`: 5 modules → candidate package `a2kay.core.call`
- `a2kay.core.field_*`: 3 modules → candidate package `a2kay.core.field`
- `a2kay.core.vault_*`: 4 modules → candidate package `a2kay.core.vault`
- `a2kay.core.write_*`: 3 modules → candidate package `a2kay.core.write`
- `a2kay.routers.entity_*`: 3 modules → candidate package `a2kay.routers.entity`
- `a2kay.services.discovery_*`: 3 modules → candidate package `a2kay.services.discovery`
- `a2kay.services.entity_*`: 3 modules → candidate package `a2kay.services.entity`
- `a2kay.services.graph_*`: 6 modules → candidate package `a2kay.services.graph`
- `a2kay.services.history_*`: 3 modules → candidate package `a2kay.services.history`

## Composition roots

- `a2kay.routers.entity`: reaches 20 units of `a2kay.services`; 45 test files import it
- `a2kay.routers.admin`: reaches 17 units of `a2kay.services`; 8 test files import it
- `a2kay.app`: reaches 7 units of `a2kay.routers`, 14 units of `a2kay.services`; 83 test files import it
- `a2kay.serve`: reaches 7 units of `a2kay.services`, 13 units of `a2kay.transport`; 17 test files import it
- `a2kay.routers.graph`: reaches 12 units of `a2kay.services`; 17 test files import it
- `a2kay.routers.meta`: reaches 6 units of `a2kay.services`; 5 test files import it
- `a2kay.routers.search`: reaches 6 units of `a2kay.services`; 0 test files import it
- `a2kay.__main__`: reaches 5 units of `a2kay.owner`, 4 units of `a2kay.services`; 6 test files import it
- `a2kay.mcp.server`: reaches 5 units of `a2kay.services`; 22 test files import it
- `a2kay.jobsdk.ctx`: reaches 4 units of `a2kay.routers`; 10 test files import it
- … and 3 more (see the JSON)

## Drafted contracts

- `independence` over `a2kay`: 772 imports flagged
- `independence` over `a2kay.services`: 162 imports flagged
- `independence` over `a2kay.core`: 67 imports flagged
- `independence` over `a2kay.services.jobs`: 18 imports flagged
- `independence` over `a2kay.services.search`: 18 imports flagged
- `independence` over `a2kay.routers`: 15 imports flagged
- `independence` over `a2kay.services.files`: 13 imports flagged
- `layers` over `a2kay.services`: 13 imports flagged
- `independence` over `a2kay.cli`: 9 imports flagged
- `layers` over `a2kay`: 9 imports flagged
- … and 10 more (see the JSON)
