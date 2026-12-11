# verbs-graphql: spec

Decision: ADR 0040. Design: `design.md` in this folder. The epic bead carries the summary; this file is the long form.
Order of work: the research ticket (section "Research first") runs before any build ticket. First release = stage one only.

## Problem Statement

A verbs app (FastMCP-first, built on `verbs`) serves MCP, a CLI and an HTTP API. Clients that want typed entities with link
edges, filters and connections in one round trip have no surface for it. a2kay's entity kinds are runtime data (an ontology),
so the surface cannot be hand-written per app. Every FastMCP-first app will meet the same need, so writing it per app repeats
the work and drifts.

## Solution

`await app.graphql(auth=...)` mounts `POST /graphql` (GraphQL-over-HTTP, async) on the same port, beside `/v1`. Layer 1
projects each verb that opted in; layer 2 gives an app's resources (a2kay: its kinds) native types, edges, connections and
typed inputs. All of it lives in the shelf package `verbs-graphql`; an app writes only what is its own.

## Scope of the first release (stage one)

| stage | verbs on GraphQL | status |
|---|---|---|
| 1 | entity verbs, `feedback` | this spec |
| 2 | ontology writes (register, update, delete type, constitution set) | later, its own owner decision |
| 3 | `reindex`, `reconcile`, `run_job`, `sync` | later, each by its own owner decision |
| never | `trust_vault`, `export_vault` | out |

`graphql` is opt-in: a verb is on it only when its tag lists it. Adding a later stage is adding tags.

## Research first (ticket R0, before any build ticket)

Each item ends in a comment on R0 with the finding and the decision it changes; the limits numbers are measured here.

1. graphql-core: current version; `@oneOf` support; how absent vs null reaches a resolver (`Undefined`).
2. GraphQL-over-HTTP: the status table per media type (`application/json`, `application/graphql-response+json`).
3. a2kay `graph_query` and backlinks (answered from a read of a2kay, 2026-12-11): the N+1 is narrow. A filtered or searched list is one `find` (up to `limit` rows, default 20). A forward link is `read(refs=[...])`, at most 20 per call (`MAX_REFS`), and the loader dedups. Only a backlink or children list per parent is a problem: `find(backlinks_of=...)` takes one ref, and `find(queries=[...])` takes at most 10 (`MAX_QUESTIONS`, built for LLM agents on MCP), so 50 parents cost 50 queries in 5 calls. The graph store has the primitives (`match_uris`, `backlinks`, `contains`); the visibility filter stays in the app. **Still to confirm in R0:** whether `where` accepts a list of values, and whether a range works on ids. Outcome: the a2kay adapter gets an app-side batch read (see the adapter ticket); MCP's `find` and its cap do not change.
4. Real kind and field names across packs and plugins (answered in `research.md`: the a2kay checkout's ontology YAML has 27 distinct kind names and 260 fields, 0 invalid; external packs and the owner's live vault not seen).
5. Schema rebuild time at pack scale (hundreds of kinds); decides whether "atomic after every ontology change" holds.
6. Can the in-process verb hook carry a2kay's call context (`current_call`, principal, sensitivity) so `audited` and visibility still work?
7. How a verb's contract names its expected outcomes (a marker on the `a2effect` class, or a declared union): decides payload member vs `extensions`.
8. Limits numbers: maximum `first`, depth, cost budget, alias cap, timeout, each measured against the fixture apps.
9. Whether a cursor-paging package already exists in the catalog.

## User Stories

1. As an app author, I want `await app.graphql(auth=...)` to give me a typed schema from my verbs, so that I write no GraphQL.
2. As an app author, I want a verb to reach GraphQL only when its tag lists it, so that a new verb never leaks onto a surface unreviewed.
3. As a client, I want a read-only verb as a Query field and a writing verb as a Mutation field, so that the schema says what is safe.
4. As a client, I want pydantic parameters as input types and returns as object types, so that I can generate typed code.
5. As a client, I want a verb's overloads to appear as distinct fields, so that single and batch forms are both reachable.
6. As a client, I want each entity kind as its own object type with typed fields, so that I never filter a generic node by a kind string.
7. As a client, I want a link field to be a typed edge to the target type, so that I follow relations in one query.
8. As a client, I want a link that may point to several kinds to be a union and one that may point anywhere to be `Entity`, so that polymorphic links stay typed.
9. As a client, I want backlinks as connections on the target kind, so that I can read what points at an entity.
10. As a client, I want connections with `first`/`after`, `pageInfo` and `totalCount`, so that I page without guessing.
11. As a client, I want typed `where` and `orderBy` per kind, so that a wrong field is a validation error.
12. As a client, I want `node(id:)` and a global search returning `Entity`, so that I can open anything by id.
13. As a client, I want `createX` and `updateX` per kind with typed inputs, so that bad values fail before the verb runs.
14. As a client, I want "clear this field" and "leave it alone" to differ, so that an update never erases data by accident.
15. As a client, I want `{add, remove, replace}` on set fields, so that I change members without rewriting the set.
16. As a client, I want `expectedVersion` and a typed `VersionConflict {currentVersion}` result, so that I can retry on a conflict.
17. As a client, I want `dryRun` to say what would change, so that I can preview a write.
18. As a client, I want a batch update to be atomic, so that a partial failure leaves nothing half done.
19. As a client, I want expected domain outcomes as payload members and everything else in `errors[].extensions`, so that I know where to look.
20. As a client, I want attachments uploaded over HTTP and passed by id, and downloaded as a URL field, so that GraphQL stays JSON.
21. As an owner, I want a hidden entity to be absent through links, backlinks, counts, filters, search and `node`, so that nothing leaks.
22. As an owner, I want the same `BrowserGuard` in front of `/graphql`, `/v1` and MCP, with no token of its own, so that security stays one model.
23. As an owner, I want queries bounded (`first` required with a maximum, depth, cost, aliases, timeout), so that one request cannot starve MCP on the shared process.
24. As an owner, I want the schema rebuilt after an ontology change without dropping in-flight requests, so that edits never break a client mid-call.
25. As an owner, I want a failed rebuild to leave the old schema live and be reported as a finding, so that an ontology write is never refused by a surface.
26. As an owner, I want kinds and fields with odd names to map to stable GraphQL names with the original in the description, so that nothing is silently renamed.
27. As an app author with no ontology, I want typed resources from pydantic classes and two bound callbacks, so that I get edges and connections without a dynamic model.
28. As a package maintainer, I want a golden SDL snapshot per fixture, so that a schema change is a visible diff.
29. As a package maintainer, I want the batching loader as a module with no GraphQL imports, so that it can be extracted later for REST handlers.
30. As a later maintainer, I want a seam for a Subscription root, so that subscriptions need no rewrite.

## Implementation Decisions

- **Packages:** new `verbs-graphql` (depends on `verbs` and graphql-core); a batching loader as a module of it (owner, 2026-12-11:
  first a module, no standalone package now; no GraphQL imports, per request, keyed, so it can be extracted later); `verbs` gains exactly three hooks: (a) mount extra routes under
  the same `auth` wrapper as `app.api()`, (b) call a verb in-process through the guarded path (wire errors, audit,
  `read_only`, surface tags) with no HTTP loopback, taking a call context from the app (principal and visibility; owner-ruled: job-style principal, normal visibility by default; the package never widens it), (c) a public read of its operations (today the private `_ops.operations`).
  Hook (a)'s final shape (extra routes vs `app.serve()`) is settled after R0 item 6.
- **Modules inside `verbs-graphql`:** `generic` (layer 1), `schema` (entity layer, imports no `verbs`), `transport`, `names`,
  `errors`, `limits`, `testing`.
- **Layer 1:** a read-only verb is a Query field, any other a Mutation field; pydantic parameters become input types,
  returns object types; `Reply[T]` is `T`; overloads follow `_ops` naming (`name`, `name_2`); loose objects are a `JSON`
  scalar; a verb bound to a resource leaves layer 1.
- **Neutral model (frozen types the package owns):** a resource has a name, typed fields (string, int, datetime, bool,
  object, link, inline; `many`; enum; required; the operators the field supports, e.g. text and links `=` and `!=`, ordered values ranges), edges (target resource, several, or any), optional capabilities (set
  fields, `version`). Two producers: static (pydantic classes marked `@resource`) and dynamic (the app converts its ontology).
  Containers, inline kinds, `time`, `summary`, `ui` are not in the model (see `design.md`, flagged table).
- **Callbacks the app owns, each applying visibility:** `fetch(ctx, ids)` (batch, hidden absent) and `find(ctx, [FindArgs])`
  (batch of page requests). Writes call the app's verbs by a name map through hook (b).
- **Schema shape:** per resource an object type, connection, edge, `Where`, `OrderBy`, `CreateInput`, `UpdateInput`, set-op
  inputs; shared `PageInfo` and scalar filter inputs; thunked fields; interface `Entity` (id, kind, version, title, parent);
  every link field nullable.
- **Mutations:** per-kind create/update, one generic delete, batch through the verb's atomic `items`; absent vs null kept; the
  verb stays the authority on semantics. After a mutation the request's loaders are cleared.
- **Errors:** two channels by rule (ADR 0040 decision 10); HTTP status per GraphQL-over-HTTP, never the verb's `http_status`.
- **Rebuild:** build aside, swap atomically, each request pins its schema, schema hash in `extensions`; the surface never
  vetoes an ontology write; a failed build keeps the old schema and is reported as a finding the app surfaces.
- **Names:** deterministic; a collision or reserved name gets a short suffix from the hash of the original name; reverse map;
  original name in each description; a build never fails on names. Enums on input and filters, strings on output
  (owner, ratified).
- **Transport:** `application/json` required, `application/graphql-response+json` accepted, no GET operations, introspection on.
- **Auth:** none of its own; mounted under the app's guard (ADR 0040 decision 6).
- **a2kay adapter (outside this repo, a later ticket):** `UiModel` conversion, `fetch`/`find` over `entity_read` and
  `graph_query` with visibility and chunking, an app-side batch read (many parents in, backlinks or children per parent out, one call, visibility applied) behind the loader's `find` callback, the verb-name map, `graphql` tags on the stage-one verbs, one enabling call.

## Testing Decisions

- **Seam: the HTTP request.** One seam: `POST /graphql` against the in-process ASGI app, through the package's test client
  (in-process ASGI, asserts no `errors` unless expected). Unit tests only for single rules (the name mapper, the cursor codec,
  the loader) as tables.
- **A good test** states the behaviour as a client sees it; it never reads resolver internals.
- **Hermetic and parallel-safe** (docs/agents/testing.md); no retries, no sleeps.
- **Two fixture apps are the reuse proof:** (1) an a2kay-like dynamic ontology (kinds with links, a hierarchy modelled as
  edges, sets, versions, a sensitive entity); (2) a static books / authors / loans app with no ontology, versions, sets or
  sensitivity. One schema builder passes both; a real third consumer closes the claim, until then it is unproven.
- **Scenarios** (plain pytest named by the scenario; Given/When/Then here as the contract; `pytest-bdd` only where a step is shared):

  | # | scenario | fixture |
  |---|---|---|
  | S1 | Given a read-only verb with the `graphql` tag, When the schema is introspected, Then it is a Query field; a writing verb is a Mutation field | both |
  | S2 | Given a verb without the tag, Then it is absent from the schema and a query for it is a validation error | both |
  | S3 | Given an overloaded verb, Then each overload is a distinct field with its own arguments | both |
  | S4 | Given a verb that raises an `a2effect` error, Then `errors[].extensions` carries code, type, http_status and detail | both |
  | S5 | Given a kind with a link field, When I query it, Then I get a typed edge; a union or `Entity` for several or any target | dynamic |
  | S6 | Given a hidden entity, When I reach it by link, backlink, count, filter, search, `node` or a mutation payload, Then there is no trace (null, absent, count excludes it) | dynamic |
  | S7 | Given a connection, When I omit `first` or exceed the maximum, Then the request is refused; paging by cursor returns every row once | both |
  | S8 | Given a typed `where`, When I filter on a wrong field or type, Then it is a validation error | both |
  | S9 | Given an update with a field absent vs null, Then absent leaves it and null clears it | dynamic |
  | S10 | Given set fields, When I add, remove or replace, Then the members change as the verb does; `replace` with others is refused | dynamic |
  | S11 | Given a stale `expectedVersion`, When I update, Then the payload is `VersionConflict` with `currentVersion` and no `errors` entry | dynamic |
  | S12 | Given `dryRun`, Then nothing is written and the payload says what would change | dynamic |
  | S13 | Given a batch update where one item fails, Then none is written | dynamic |
  | S14 | Given a verb that elicits, When called over GraphQL, Then `errors[].extensions.code` is the elicitation-unavailable code | both |
  | S15 | Given a foreign `Origin` or `Host`, Then `/graphql` is refused exactly as `/v1` is, and no token is asked | both |
  | S16 | Given an ontology change, When a request is in flight, Then it finishes on its pinned schema and the next request sees the new schema and a new hash | dynamic |
  | S17 | Given a build that fails, Then the ontology change stands, the old schema stays live and a finding is reported | dynamic |
  | S18 | Given hostile names (hyphens, a leading digit, `__x`, a kind `ProjectEdge`, a field `id`, `Query`), Then names are stable, suffixed on collision, the original is in the description and no build fails | dynamic |
  | S19 | Given a new kind, Then no existing type is renamed | dynamic |
  | S20 | Given a query over the depth, cost or alias limit, or past the timeout, Then it is refused or cut with the limit named | both |
  | S21 | Given a non-JSON content type or a GET operation, Then the transport refuses it per the status table | both |
  | S22 | Given an in-process GraphQL call under the app's default context, When I reach a `private` or `restricted` entity by any route (link, backlink, count, filter, search, `node`, mutation payload, generic verb), Then it never appears; only an explicit app opt-in widens the view, and restricted consent answers `consent_unavailable` | dynamic |

- **Golden SDL:** one sorted snapshot per fixture; the determinism test builds twice, in two verb orders, and compares bytes.
- **Leak matrix:** S6 and S22 over every route, table-driven.
- **Parity:** each mutation and its verb return the same result and error class.
- **Degradation:** the existing verb x surface test gains the `graphql` surface.
- **Prior art:** `verbs` `testing_degradation`, `testing_query`, `testing_stale304` (a `testing` module per surface), the
  mcp-http golden snapshots of ADR 0037, `asgi-gate` for the guard.
- **See each guard red** before trusting it (break the code, watch the test fail).

## Out of Scope

Subscriptions (a2kay-ilo9 paused; leave a seam), multipart uploads, persisted queries, per-user roles, federation, ETag/304 on
POST, ontology writes and the four admin verbs (stages 2 and 3), any a2kay-side change except the adapter ticket, which lands in a2kay's own repository.

## Further Notes

- Done = the scenarios green and `just check` green; the epic closes when stage one ships and the fixtures pass.
- Tickets (a later step, its own owner yes): R0 first, then loader, hooks, layer 1, entity layer, transport and limits, testing
  helpers, fixtures, a2kay adapter. Blockers created first.
- Nothing here lists a2kay verb names in the package; tags do that.

## Decisions (owner, 2026-12-11: "let's do it all", "I agree with your approaches")

| # | decision | state |
|---|---|---|
| 1 | Seam: `POST /graphql` through an in-process test client | settled |
| 2 | Enums on input and filters, plain string on output (ADR 0040 decision 9) | settled |
| 3 | Scenarios S1 to S22 are plain pytest named by the scenario; no pytest-bdd | settled |
| 4 | Loader: a module of `verbs-graphql` first, no GraphQL imports so it can be extracted later; no standalone package now | settled |
| 5 | Hook (a): extra routes under `auth`, or a composed `app.serve()` over MCP, API, GraphQL and UI | open; its own ticket, settled after R0 item 6 |
| 6 | Trust: the epic and its tickets stay `trust=proposed`; the owner raises them separately | left as filed |
| 7 | Third consumer: the real app that proves the model is not a2kay-shaped (a2web covers layer 1 only) | open; its own ticket |
| 8 | Visibility of an in-process call: job-style principal, NORMAL by default; wider only by an explicit app opt-in; restricted consent stays `consent_unavailable`; the hook takes the call context from the app (owner: "Yes, normal visibility") | settled |
| 9 | Marker for an expected domain outcome (decision 10): none exists; build it on `a2effect`'s `Refused`/`refusal_of`, or another mark | open (R0 item 7) |
| 10 | Status for data with errors: 200, or the draft spec's 294 (and what `application/json` clients get) | open (R0 item 2) |
| 11 | Limits numbers, proposed in `research.md`: `first` 20 default / 100 max, cost 10,000 estimated objects, 50 aliases, depth 8, timeout 10 s (the timeout is unmeasured) | open (R0 item 8) |
