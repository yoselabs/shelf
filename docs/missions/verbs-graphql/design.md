# verbs-graphql: design note

Decision draft: `docs/adr/0040-graphql-is-a-surface-of-the-verb-registry.md`. Status: grilled, not specced, nothing built.

## Reuse requirement (owner, 2026-12-11)

Every app is FastMCP-first on `verbs` and will need GraphQL beside HTTP. a2kay is the first consumer, never the shape.
A second app with no ontology gets a typed surface from `await app.graphql(auth=...)` with no adapter.

### Does the two-layer split hold? Yes, with one correction

| | layer 1 (registry only) | layer 2 (resource model, opt-in) |
|---|---|---|
| input | verbs, `readOnlyHint`, pydantic params and returns, `a2effect` errors | resources: fields, edges, `fetch`, `find`, optional write verbs |
| gives | Query/Mutation fields, input and object types, error `extensions` | edges, connections, typed `where`, backlinks, batching, identity, per-resource create/update |
| adapter | none | static app: mark pydantic classes + bind `fetch`/`find`; dynamic app (a2kay): a model producer + the same bindings |

Correction: the resource model has **two producers**, static (pydantic classes) and dynamic (a2kay's ontology). a2kay is the
dynamic case only; the schema builder takes the model, not its source.

Layer 1 alone is too weak to be native when the domain is related resources:
- no typed edges: `owner_id: str` stays a string, never a `Person`;
- no connections or paging unless every verb copies one convention;
- no batching, so no dataloader and N+1 on any nesting;
- no identity (`node(id:)`), no shared interface, no typed `where` (a `filter: dict` is a `JSON` scalar);
- a verb returning `dict` or `list[dict]` is `JSON`, not a type.
It is native for an app whose domain is its verbs (a2web: `query(url) -> Page`, `save(url) -> Saved`).

### Smallest adapter per app

| app | writes |
|---|---|
| verbs-only (a2web) | nothing: `await app.graphql(auth=gate)` |
| static resources | mark pydantic classes `@resource`; bind `fetch(ids)` and `find(args)` (verbs already in the registry where they batch) |
| dynamic resources (a2kay) | model producer (`UiModel` to `Kind`/`Field`), `fetch`/`find` over its verbs with visibility, verb-name map, `graphql` tags on the verbs it opts in |

### Flagged: in the model only because of a2kay's ontology (keep out of the package model)

| a2kay concept | in the package? |
|---|---|
| container/leaf shape, `parents`, `children` | no: edges (`parent` edge, `children` backlink) |
| `storage: inline` kinds | no: an object type without a connection |
| `time`, `summary`, `ui` hints | no: description or `extensions`, passed through by the adapter |
| `link_to` empty = any | yes as "edge to any resource" (`Entity` interface); any app with polymorphic links needs it |
| set fields with `add`/`remove`/`replace` | yes as a field capability, off by default |
| optimistic `version` | yes as a resource capability, off by default |
| sensitivity visibility | no: the callbacks' business; the package only guarantees nullable edges and context pass-through |
| `where` operators of `graph_query` | no: the package builds typed filters per field from the model's `operators`; the adapter maps them to `find` |

Proof: the package tests carry two fixture apps (an a2kay-like dynamic ontology; a static books/authors/loans app with no
versions, sets or sensitivity). One builder passes both. A real third consumer closes the claim; until then unproven.

## Clients

- GraphQL sits **alongside** the owner API (`/v1`); neither replaces the other and a deployment may offer people either.
  No client is privileged; per-kind types are for any client.
- Caveats, not rankings: an LLM client pays ~300 types of introspection against one `graph_query` description (agents keep
  MCP); a client that generates types from the schema sees them change with the ontology (schema hash in `extensions`).

## Packages

| package | does | depends on |
|---|---|---|
| `verbs` (existing) | gains three hooks: mount extra routes under `auth`; in-process guarded verb call; public read of operations (today `_ops.operations`) | unchanged |
| `verbs-graphql` (new) | generic layer, entity layer, transport, limits, error map, `testing` | verbs, graphql-core |
| app adapter (a2kay) | model conversion, read callbacks, verb-name map, tags | verbs-graphql |

Inside `verbs-graphql`, modules: `schema` (entity layer; imports no `verbs`), `generic` (annotations to fields),
`loader`, `transport`, `names`, `errors`, `testing`.

## Neutral model

The package owns frozen types; the app converts into them.

| type | holds |
|---|---|
| `Kind` | name, storage (file or inline), parents, children, time fields, summary fields, `Field` list, `ui` passthrough |
| `Field` | name, type family (string, int, datetime, bool, object, link, inline), `many`, enum values, required, `link_to` (empty = any), `operators` (what a filter on it may use; a2kay: `=`/`!=` on text and links, ranges on datetime, int, float and ordered enums, no list or `in`) |

Source in a2kay: `UiModel` from the ontology `ui` verb (`wire/models/ontology.py`); the adapter maps it.

## Callbacks (the app owns visibility in every one)

| callback | contract |
|---|---|
| `fetch(ctx, ids)` | entities by id, batch; hidden ones absent; `ctx` is the app's call context (job-style principal, normal visibility unless the app opts in) |
| `find(ctx, [FindArgs])` | batch of page requests: kind, `where`, order, cursor, parent, backlinks_of, outgoing_of, counts; hidden filtered inside |
| verb names | `{create, update, delete}`; called in-process through the verbs hook, which takes the call context from the app |

## Schema shape

- Per kind: object type, connection, edge, `Where`, `OrderBy`, `CreateInput`, `UpdateInput`, set-op inputs.
- Shared across kinds: `PageInfo`, `StringFilter`, `IntFilter`, `DateTimeFilter`, `LinkFilter`. Fields thunked (cycles).
- Interface `Entity` (id, kind, version, title, parent). A link to one kind is that type; to several kinds a union named
  from the sorted members, deduplicated; to any, `Entity`.
- Link fields nullable always. Backlinks are connections on the target kind. `node(id:)` and global search return `Entity`.
- Set fields: `{add, remove, replace}`, `replace` exclusive.
- Generic layer: read-only verb is a Query field, other is a Mutation field; return types from the verb's annotation.

## Mutations

| verb argument | GraphQL |
|---|---|
| `fields: dict` | typed per-kind input; absent is distinct from null |
| `add`/`remove`/`replace` | set-op input per many-field |
| `version` | `expectedVersion`; conflict is a payload member `VersionConflict {currentVersion}` |
| `validate_only` | `dryRun`; payload says what would change |
| single and batch overloads | `createX`/`updateX` plus `updateXMany(items)` mapped to the verb's atomic `items` |
| `edits`, `body` | body inputs |
| `attach`, `body_file` | not in GraphQL (every client): HTTP upload, then the attachment id; download is a URL field |
| elicitation | typed error `ELICITATION_UNSUPPORTED` (the API answers 501) |

After a mutation the request's loaders are cleared. Verify before spec: absent vs `Undefined` in the pinned graphql-core,
`@oneOf` support for set ops.

## Transport, limits, errors

- `application/json` required, `application/graphql-response+json` accepted; no GET operations; HTTP status per the
  GraphQL-over-HTTP spec for the negotiated type (verify the exact table at spec time).
- Limits (owner): `first` required with a max, depth, multiplicative cost, alias cap, timeout, introspection on. The numbers are unset; they are measured at the spec step.
- Two channels, by rule: an expected domain outcome the verb's contract names (`VersionConflict`, not found on a lookup) is a
  payload union member; everything else (defects, argument validation, limits, elicitation unavailable, untyped) is
  `errors[].extensions {code, type, http_status, detail}`, the problem+json vocabulary.
- Verify: how a verb's contract names its expected outcomes (a marker on the `a2effect` class, or a declared union).

## Auth

No new strategy: the app's own (a2kay ADR 0066, decision 6): no token on the server, the network is the boundary
(loopback locally; homelab: private network behind a login, the MCP gateway with Google login). One `BrowserGuard` in front
of the whole port covers MCP, API, UI and GraphQL; GraphQL mounts under it and carries no token. `asgi-gate` token gates
remain an optional per-app choice for a deployment with no proxy. A port published with no login in front is outside
the model, as for MCP writes. Read-only principal, if ever added, omits the Mutation type.

## Rebuild

Build aside, swap; requests pin the schema at start. The surface never vetoes the ontology: if a build fails, the
ontology write has already succeeded, the old schema stays live, and the failure is reported as a finding the app surfaces. Hash in `extensions`.
Trigger: the app's ontology-change event (YAML edits and MCP writes too).

## Surface default and verb list

`verbs` puts every verb on every surface unless `surfaces=` limits it. `graphql` is **opt-in** (owner): a verb is on it
only when its tag lists it; the package lists no names. Staging (owner: "for 2 ship entity and feedback first"):

| stage | verbs |
|---|---|
| 1, first release | entity verbs, `feedback` |
| 2, next | ontology writes: register, update, delete type, constitution set |
| 3, after, each by its own owner decision | `reindex`, `reconcile`, `run_job`, `sync` |
| never | `trust_vault`, `export_vault` |

Why: the admin verbs are tagged CLI-only in a2kay today, so MCP does not expose them; GraphQL would give a logged-in caller
more than MCP does. The opt-in tag makes adding them later free.

## Names (owner)

Deterministic type names from kind names; a collision or reserved name gets a short suffix from the hash of the original
name (never iteration order); reverse map and original name in each description; a build never fails on names.

## Tests

- Golden SDL snapshot from a fixture ontology, sorted, one per fixture (not the owner's vault).
- Leak matrix: every route to a hidden entity (link, backlink, count, filter, search, `node`, mutation payload).
- Parity: each mutation and its verb return the same result and error class.
- Rebuild: a request in flight across a swap finishes on its pinned schema.
- Hostile names: hyphens, digits, `__x`, a kind `ProjectEdge`, a field `id`: stable suffixes, no build failure, adding a kind renames no other.
- Degradation: the existing verb x surface test gains the `graphql` surface.

## What the a2kay adapter holds

1. `UiModel` to neutral `Kind`/`Field` conversion.
2. `fetch` and `find` over `entity_read` and `graph_query`, visibility applied (ADR 0077), `find` chunked into `queries` of ≤10.
3. The verb-name map for create, update, delete.
4. The `graphql` tag on each verb it opts in.
5. One call enabling the surface on the app, beside `app.api(...)`.

Target: small; the size is measured when the adapter lands, not promised.

## Generalization ledger (kept current; add a row each time a piece looks reusable)

| piece | reuse | home now | promote when |
|---|---|---|---|
| verbs to GraphQL by annotations (generic layer) | every verbs app (a2web too) | `verbs-graphql` | already generic |
| in-process guarded verb call | tests, other projectors | `verbs` hook | already generic |
| mount extra routes under `auth` | any extra surface | `verbs` hook | already generic |
| per-request batching loader | REST handlers, any async code; knows no GraphQL | module `loader` (owner, 2026-12-11: a module first) | extract to its own package when a second user appears; it imports no GraphQL, so extraction is a move |
| GraphQL-over-HTTP ASGI transport (negotiation, status, limits) | any ASGI app with a graphql-core schema | module `transport` | when a non-verbs app wants it; names `asgi-graphql` beside `asgi-gate` |
| JSON-schema to GraphQL type converter | generic layer, OpenRPC-like needs | module `generic` | when a second caller appears |
| deterministic name mapper with reverse map | any projection to a stricter namespace | module `names` | when a second caller appears |
| golden SDL snapshot helper | every consumer's tests | `verbs-graphql.testing` | already generic |
| ontology neutral model + entity layer | any ontology-backed app (only a2kay today) | `verbs-graphql` (module without verbs imports) | a second ontology app |
| router composing gate over MCP, API, GraphQL, UI | every app; a2kay has it in `transport/endpoint.py` | app | next: check whether `verbs` should offer `app.serve()` |

## What moves into the shelf, what stays in the app (per piece)

| piece | home | why |
|---|---|---|
| dataloader | shelf, module `loader` of `verbs-graphql` first (owner) | no GraphQL imports so it can be extracted later; keyed per request |
| connection/edge/PageInfo builders | shelf, `verbs-graphql` | identical in every app; no cursor codec (the app's opaque cursor passes through `after`/`endCursor`; no cursor package exists in the catalog) |
| error mapping (`a2effect` to `extensions`) | shelf, `verbs-graphql` | a2effect already types errors for every app |
| depth, cost, alias, timeout limits | shelf, `transport` (later `asgi-graphql`) | pure function over the parsed document and schema |
| name mapper | shelf, `verbs-graphql` | layer 1 needs it too: snake_case verbs to camelCase fields, overload names |
| golden SDL snapshot + determinism helper | shelf, `verbs-graphql.testing` | mirrors `verbs.testing_*` |
| shared gate between API and GraphQL | shelf, `verbs` hook (a) | consistency is the owner's rule; one `auth` wraps both |
| test client (in-process ASGI, asserts no `errors`) | shelf, `verbs-graphql.testing` | every app writes the same helper otherwise |
| `Reply[T]`, overload narrowing, elicitation-unavailable error | already in `verbs`, reused | no copy |
| model producer, `fetch`/`find` bodies, visibility, verb-name map, tags | app | domain facts |

## Out of scope

Subscriptions (a2kay-ilo9 paused; leave a seam), multipart uploads, persisted queries, per-user roles, federation.

## Verify before the spec

- graphql-core current version and `@oneOf`/`Undefined` behaviour; GraphQL-over-HTTP status table.
- Backlinks per parent: `find(backlinks_of=)` takes one ref and `queries` is capped at 10, so nested backlinks are N+1; the adapter adds an app-side batch read. Confirm in R0 whether `where` takes a list of values and whether a range works on ids.
- Real kind and field names across packs and plugins (answered in `research.md`: the a2kay checkout's ontology YAML has 27 distinct kind names and 260 fields, 0 invalid; external packs and the owner's live vault not seen).
- Rebuild time at pack scale.
- Answered in `research.md`: the hook takes the call context from the app; a2kay needs a job-style principal (`as_job`) or a request context, else a call with none resolves as the CLI (full view). Owner-ruled: normal visibility by default.
