# a2kay slice map (shelf-9yzu)

Date: 2026-12-01. Base: a2kay `5072f240` (worktree `claude/intelligent-murdock-3514af`). Read-only on a2kay; nothing committed there.
Tool: grimp (engine of import-linter 2.15), `a2kay` package only, external packages excluded, 225 modules, 92 under `a2kay.services`, 1004 dependencies.
Scripts and raw output: session scratchpad `.../scratchpad/{g2,g3,g4,g5,g6}.py`, `cross.txt` (all 157 cross-slice import lines), `ic2.toml` (the drafted contract).

## What this does NOT measure (read first)

- Static import edges only. grimp counts every import statement, including function-local (lazy) imports and `TYPE_CHECKING` imports. Static closure is an **upper bound** on test reach; against the measured coverage data (`test-reach-findings.md`) it overstates ~6x (median test file executes 24 src files, static scan said 159).
- No test selection is derived here. Nothing says which tests a change would trigger. A slice that is "clean" in imports can still be reached by many tests through `tests/conftest.py` autouse fixtures (measured: `services/search/embed.py` and `services/search_warm.py` run in >90% of test files).
- Slice membership is my judgement (name prefix + edges), not a2kay's. Different grouping changes counts; the cycle structure does not.
- Dynamic imports (`importlib`, string plugin names, job files loaded by path) are invisible to grimp.
- Test-to-module links in section 3 are `import` statements in `tests/**/*.py` (AST scan), module level and lazy alike. Not coverage.
- Not run: `just check`, any test, any eval.

## 1. Slices inside `a2kay.services`

92 modules: 13 in `files/`, 13 in `jobs/`, 11 in `search/` (+`search_warm`), 3 in `llm/`, the rest flat. Prefix clusters:

| slice (prefix) | modules | note |
|---|---|---|
| graph | graph_store, graph_store_schema, graph_edge_rules, graph_indexer, graph_inline_index, graph_leg | 6 |
| files (package) | 13 | markdown storage, walk, parse, placement |
| entity | entity_store, entity_store_memory, entity_view | 3 |
| discovery | discovery, discovery_catalog, discovery_views | 3 |
| history | history, history_sync, history_sweep | 3 |
| audit | audit_store, audit_middleware | 2 |
| jobs (package) | 13 | |
| llm (package) | llm, budget, select | 3 |
| search (package) | 11 + search_warm | |
| links | link_names, link_resolution | 2 |
| other singles | retrieval, indexes, validation, content_checks, excerpts, findings, projection, addressing, suggest, query_filter, ontology_store, asks, skills, watcher, reconciler, novelty, duplicates, ... (about 35) | |

Cross-slice edges (import statements, prefix slices above; intra-slice excluded): **157 statements over 127 module pairs.** Top, measured:

| from -> to | statements |
|---|---|
| retrieval -> search | 16 (12 are lazy, function-local) |
| discovery -> ontology_store | 5 |
| files -> ontology_store | 4 |
| links -> graph | 4 |
| validation -> files | 4 |
| retrieval -> graph | 4 |
| everything else | 3 or fewer each |

Fan-in (how many slices import it): **graph 21**, files 10, content_checks 8, ontology_store 7, addressing 5, findings 4, then 3 or fewer. Slices nobody imports (fan-in 0): discovery, watcher, reconciler, feedback_store, conversation_twins, vault_clone, duplicates, novelty, action_review, new_entity_hints, gaps, schema_suggestions, task_trust, consent, retired_fields.

Dependency-heavy out: entity 9, files 9, retrieval 9, discovery 7, links 7, validation 5, search 5.

## 2. Cycles between slices

Strongly connected components of the slice graph:

1. **One component of 12 slices**: action_source, addressing, effective_trust, entity, files, graph, indexes, links, ontology_store, query_filter, suggest, validation. This is the entity store. It cannot be layered or made independent without breaking cycles first.
2. retrieval <-> search
3. jobs <-> llm
4. content_checks <-> excerpts

Mutual pairs (both directions) with the exact lines:

| pair | A imports B | B imports A |
|---|---|---|
| graph <-> files | files/placement:44 `from a2kay.services.graph_store import GraphReads`; files/store:76 `... import GraphStore` | graph_indexer:59 `from a2kay.services.files.identity import type_of`; :60 `files.walk import iter_stored, read_entity`; :78 `files.walk import VaultReader` |
| files <-> entity | files/store:43 `from a2kay.services.entity_store import (`; files/verify:29 `... import EntityStore` | entity_store_memory:56 `from a2kay.services.files import attachments as rules`; :57 `files.attachments import wire_too_large` |
| entity <-> links | entity_view:33 `from a2kay.services.link_resolution import mask_withheld_links, read_view` | link_names:35 `from a2kay.services.entity_store import EntityStore` |
| files <-> indexes | files/store:64 `from a2kay.services.indexes import IndexSet, SearchWriter` | indexes:41 `from a2kay.services.files.walk import VaultReader, iter_indexable` |
| files <-> validation | files/store:66 `from a2kay.services.validation import ValidationResult, ValidationService` | validation:45-48 `from a2kay.services.files import documents`; `files.identity import type_of`; `files.parse import unwritten`; `files.walk import iter_indexable` |
| ontology_store <-> query_filter | ontology_store:111 `from a2kay.services.query_filter import route_problem` (lazy, `# noqa: PLC0415`) | query_filter:41 `from a2kay.services.ontology_store import require_type` |
| retrieval <-> search | retrieval: 16 lines, e.g. :78 `from a2kay.services.search.index import SearchStore`, :79 `search.query import Hit, Results, Tiers`, 12 more lazy | search_warm:64 `from a2kay.services.retrieval import Retrieval` |
| jobs <-> llm | jobs/scheduler:40 `from a2kay.services.llm.budget import spent_today` | llm/budget:18 `from a2kay.services.jobs.manifest import discover_all` |
| content_checks <-> excerpts | content_checks:44,45,53 `from a2kay.services.excerpts import advice / record_text_of / RecordText` | excerpts:31 `from a2kay.services.content_checks import NameIndex` |

## 3. Composition roots (modules importing across layers)

The existing `layers` contract (entrypoints > app > routers > services > wire|transport > core) is KEPT today, so no service imports upward. Cross-slice fan-out is concentrated in the layers above `services`. Modules outside `services` that import 4 or more service slices (grimp, direct imports):

| module | service slices imported | other layers imported | tests importing it (AST, module-level+lazy) |
|---|---|---|---|
| routers.entity | 20 | core, wire | 45 files across core, routers, services, usecases, root |
| routers.admin | 15 | core, wire | 8 |
| app | 13 | routers 7, core, bootstrap | 83 files (conftest, _vault, contracts, mcp, routers, sensitivity, services, usecases, 30+ root files) |
| routers.graph | 12 | core, wire | 17 |
| routers.meta | 6 | core, wire, transport | 5 |
| routers.search | 6 | core, wire | 0 direct |
| serve | 6 | transport 13, core, mcp, cli, app | 17 |
| mcp.server | 5 | core, transport, app, wire, verb_derivation | 22 |
| __main__ | 4 | transport, owner, core, app, cli, serve | 6 |
| mcp.resources | 4 | core, wire | 2 |
| routers.ontology | 4 | core, wire | 8 |
| routers._entity_helpers | 4 | core | 0 direct |

Named layer exceptions already in `pyproject.toml` (services reaching the edge): `audit_middleware -> fastmcp`, `consent -> fastmcp`, `jobs.spoke_client -> transport.endpoint`.

Measured (not static): `app.py` is executed by 133 of 365 test files (`test-reach-findings.md`). `app` and `routers.entity` are the real composition roots. A change in either is expected to select a large share of tests whatever the services layout.

## 4. Drafted contract and today's violations

Finding: **a flat prefix slice cannot be an `independence` module.** import-linter rejects `a2kay.services.history_*` ("A wildcard can only replace a whole module"). `independence` needs each slice to be one module or package, so history_*/graph_*/discovery_* must become subpackages first, or the contract must be written as `forbidden` with explicit module lists (below, which needs no moves).

Draft (full file in scratchpad `ic2.toml`, generated; direct imports only, `allow_indirect_imports = true`):

- Leaf groups (module lists): discovery {discovery, discovery_catalog, discovery_views, skills}; jobs {jobs.*, llm.*}; search {search.*, search_warm, retrieval, find_gate}; history {history, history_sync, history_sweep, git_write_lock, migration_notice, audit_store, audit_middleware}; singletons watcher, reconciler, vault_clone, feedback_store, novelty, duplicates, action_review, conversation_twins, gaps, new_entity_hints, schema_suggestions, task_trust, consent, retired_fields.
- Shared kernel (every leaf may import it, it imports no leaf): graph_*, files.*, entity_*, ontology_store, content_checks, excerpts, findings, projection, addressing, suggest, query_filter, validation, indexes, derived_store, link_*, asks, action_source, effective_trust. That is 26 flat modules plus `files/`: the 12-slice cycle from section 2 plus its satellites. It is not a small kernel.
- 18 contracts, one per leaf group ("imports no other leaf group") plus 1 "kernel imports no leaf".

Run result (lint-imports 2.15 on the scratch config): 19 contracts, **14 kept, 5 broken**. "Kernel imports no leaf" is KEPT (0 offenders). Offending imports, **6 statements**, identical with indirect imports counted:

| leaf | imports | line |
|---|---|---|
| discovery | llm | discovery:35 `from a2kay.services.llm.budget import budget_summary` |
| feedback_store | history group | feedback_store:34 `from a2kay.services.audit_store import AuditEntry, AuditStore` |
| novelty | search group | novelty:27 `from a2kay.services.retrieval import Retrieval` |
| vault_clone | history group | vault_clone:29 `from a2kay.services.history import SERVER_COMMIT_CONFIG` |
| watcher | history group | watcher:46 `from a2kay.services.history import EXTERNAL_EDIT, History, commit_external_edits`; :47 `from a2kay.services.history_sync import MergeLock` |

Several are dependency on a sibling that could be one group (feedback_store+audit, vault_clone+history, watcher+history, novelty+retrieval): merging them into one group makes the count 1 (discovery -> llm). The draft is cheap because the kernel absorbs the hard part.

What the draft does not do: it constrains nothing inside the kernel. The 9 mutual pairs in section 2 stay. A `layers` order inside the kernel is impossible until those back-edges (the minimal set to cut is not computed here) are removed.

## 5. Verdict per slice

| slice | verdict | why (measured) |
|---|---|---|
| duplicates, action_review, conversation_twins, gaps, new_entity_hints, schema_suggestions, task_trust, consent, retired_fields, reconciler | clean now | 0 offending imports in the draft; fan-in 0 |
| history (+audit) | clean now as a group | kept as a group; 3 leaf modules import it (watcher, vault_clone, feedback_store), fix by grouping |
| jobs + llm | cheap | one mutual pair (jobs/scheduler:40 vs llm/budget:18); treat as one slice; discovery -> llm/budget:35 is the one outside import |
| search + retrieval | cheap | one mutual pair (search_warm:64 vs retrieval's 16 imports); treat as one slice; novelty -> retrieval is the one outside import. Autouse conftest fixtures already pull search_warm into >90% of tests (measured), so tests will not narrow even if imports do |
| discovery | cheap | fan-in 0; 1 offending import (llm.budget) |
| watcher, vault_clone, feedback_store, novelty | cheap | 1-2 imports each, into history/audit/retrieval |
| graph, files, entity, links, indexes, validation, ontology_store, query_filter, addressing, suggest, effective_trust, action_source | entangled | one 12-slice cycle; graph has fan-in 21; 9 mutual pairs listed above |
| content_checks, excerpts | entangled (small) | mutual pair, 3+1 imports; both feed the kernel (fan-in 8 and 3) |

## Reading for the owner's question

- Import-wise, the non-kernel leaf groups can be separated from each other today by fixing 6 import statements (1 after merging sibling groups). The core entity store, which most tests reach, cannot (one cycle, `graph` imported by 21 slices).
- This says nothing about test narrowing: the measured picture (autouse fixtures, wide `usecases`/`sensitivity`/`mcp`/`routers` folders, `app` reached by 133 of 365 files) is where the reach comes from, and a leaf-slice contract does not touch it. To turn this into a test-selection key, the next step would be to measure per-slice test reach by coverage, not by this graph.
