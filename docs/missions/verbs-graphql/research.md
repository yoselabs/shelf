# verbs-graphql: R0 research note (ticket shelf-dq9j.1)

Date: 2026-12-11. Research only: no package code, nothing changed in a2kay (its checkout was read, not run). Scripts were throwaway
files in the session scratchpad, not in the repo. **Verified** = read from a primary source or run here. **Not cross-checked** = one
reading, not confirmed by a second source or by running the code.

Machine for every measurement: Apple M3 Max, CPython 3.12 (the shelf pin), graphql-core 3.3.2 from PyPI today.

## Answers

| # | item | answer | state |
|---|---|---|---|
| 1 | graphql-core: version, `@oneOf`, `Undefined` | Version 3.3.2 (`requires-python >=3.10`, no runtime dependencies listed). `@oneOf` is supported: `GraphQLInputObjectType(is_one_of=True)` prints `input One @oneOf` and a query with zero or two fields is refused ("exactly one field must be specified, and the value for that field must be non-null"). Absent vs null needs no `Undefined`: an absent argument or input field is **missing from the dict** the resolver receives, an explicit `null` (literal or variable) is `None`. So "clear" is key present with `None`, "leave alone" is key absent. | verified (run) |
| 2 | GraphQL-over-HTTP status table | See "Status table" below. Spec is still a "Current Working Draft" (no version or date on the page). A POST-only server is conformant. | verified (spec source `GraphQLOverHTTP.md`, read directly) |
| 3 | `graph_query` and backlinks | `backlinks_of` and `parent` take **one** ref (`str \| None`); `queries` takes at most 10 (`MAX_QUESTIONS`), each question runs the whole pipeline in turn; `read(refs=)` takes at most 20 (`MAX_REFS`). The store has no backlinks-for-many or children-for-many primitive (`backlinks(uri)`, `contains(uri)` take one uri; `child_counts(uris)`, `levels(uris)`, `field_values(uris, ...)` take many but return counts or values, not edges). `where` takes **no list** and has **no `in`**; range operators do **not** work on `id` or link fields (only `=` and `!=`). Range works on datetime, int, float and ordered enums. | verified (a2kay code read; not run). `_link_value` was not read in full: link `=`/`!=` only is inferred |
| 4 | Real kind and field names | Re-measured over every ontology YAML in the a2kay checkout (bootstrap core and kernel, test fixtures; the `.a2kay` folder is not a live vault): 32 kind files, 27 distinct names, 260 fields, 116 enum values. **0 invalid** GraphQL names. Kind names with `_`: `lab_result`, `list_item` (valid names, but not PascalCase). No PascalCase collisions, no reserved-name or generated-name clash (`X` vs `XEdge` and so on). Plugins and packs from outside this checkout were not seen. | verified for this checkout; the owner's live vault and external packs not cross-checked |
| 5 | Rebuild time at pack scale | See "Rebuild time" below. 42 kinds: 7 ms. 300 kinds: 53 ms. 1000 kinds: 252 ms. 2000 kinds: 547 ms. "Atomic after every ontology change" holds to at least 1000 kinds; the build runs aside, so a request never waits on it. | verified (run, synthetic schema shaped like the design) |
| 6 | Call context through the in-process hook | **It does not carry itself.** a2kay derives the call (`principal`, sensitivity) from FastMCP's request context at call time (`resolve_call`). With no request context it resolves principal `cli`, and `base_visibility` for `cli` is FULL: private and restricted content is visible. `audited` still runs (it sets the call); restricted consent raises `consent_unavailable` (nothing to ask). The in-process hook therefore must set a context, for example a job-style principal (`as_job(name)` gives `job:<name>`, normal visibility) or a real request context. `/v1` does not leak: it calls `server.call_tool`, which enters a FastMCP `Context`, so the call resolves as `mcp:unknown` at normal visibility (see below). | verified for the code read; the FastMCP behaviour probed (run) |
| 7 | Marker for "expected domain outcome" | No kind or attribute marks it. Core kinds are `input`, `auth`, `policy`, `infra`, `bug`; `bug` is the defect kind (only `internal_error` in a2kay). `a2effect` already has a value-level mechanism: `Refused[E]` / `Outcome = T \| Refused[E]` with `refusal_of(call, *errors)`, which turns a raised instance of the listed classes into a value. `version_conflict` is kind `policy`, http 409, `retryable`, and carries `details.current`. | verified (code read) |
| 8 | Limits numbers | See "Limits" below. | measured basis for CPU; timeout not measured |
| 9 | Cursor-paging package in the catalog | None for Relay-style connections. `jsonl-log` has a byte-cursor for live files (a different job). a2kay's `find` already returns an opaque cursor (`CursorMismatchError`, `CursorExpiredError`), so the package can pass `after` and `endCursor` through as opaque strings and needs **no cursor codec**. | verified (catalog grep; a2kay error classes read) |

## Status table (GraphQL-over-HTTP draft, item 2)

One rule set, not one table per media type: `application/json` is handled as if `application/graphql-response+json` was asked, except that a
2xx response carries `Content-Type: application/json`.

| case | status |
|---|---|
| JSON parse failure | 400 |
| invalid request parameters | 422 |
| document parse failure | 400 |
| document validation failure | 422 |
| operation cannot be determined | 422 |
| variable coercion failure | 422 |
| success (data, no errors) | SHOULD 200 (2xx is a MUST when data is non-null) |
| data and errors (partial or null data) | SHOULD **294** (a custom code clients must treat as 200); the spec warns it may be mishandled by caches and tooling |
| no well-formed response possible | 4xx or 5xx, and MUST NOT use `application/graphql-response+json` |
| unsupported request Content-Type | 415 (SHOULD) |
| Accept has no supported type and no `application/json` | 406, or the server may ignore Accept |
| GET or any unsupported method | 405 with an `Allow` header (`Allow: POST` for this server) |

Request side: a server MUST accept POST with a UTF-8 `application/json` body and MUST support `application/graphql-response+json` responses;
a GET must never run a mutation. No GET at all is conformant.

## Rebuild time (item 5)

Synthetic schema built with graphql-core thunks, shaped like the design: per kind an object type (4 base fields, 5 scalars, a link, a
set-valued link connection, backlink connections), connection, edge, `Where`, `OrderBy`, create and update inputs, plus shared filters,
`Entity`, `Query`, `Mutation`. Best of 3.

| kinds | types | build ms | validate ms | print SDL ms | SDL size |
|---|---|---|---|---|---|
| 42 | 312 | 5 | 3 | 2 | 57 KB |
| 100 | 718 | 11 | 6 | 4 | 137 KB |
| 300 | 2118 | 34 | 20 | 12 | 418 KB |
| 1000 | 7018 | 187 | 65 | 39 | 1.4 MB |
| 2000 | 14018 | 416 | 131 | 80 | 2.8 MB |

The ~300 types for 42 kinds matches the ADR's estimate. Rebuild is a background cost; it blocks nothing if built aside and swapped.

## Limits (item 8)

Measured on the 42-kind schema, trivial in-memory resolvers (no I/O, so it is event-loop time):

| measurement | result |
|---|---|
| parse + validate, 50 / 100 / 500 / 1000 / 5000 aliases | 5.4 / 10 / 52 / 99 / 537 ms |
| parse + validate, nesting depth 3 / 8 / 20 / 40 | 0.6 / 0.7 / 1.2 / 1.8 ms (flat: depth is not a validation cost) |
| execution, 8,000 objects (depth 2, first 20) | 41 ms (about 5 us per object) |
| execution, 125,000 objects (depth 2, first 50) | 611 ms |
| execution, 1,000,000 objects (depth 2, first 100) | 4.4 s, blocking the shared event loop |

a2kay has **no maximum on `limit`** (default 20, or 10 with text; only a negative value is refused), so the GraphQL layer is the only backstop.

Proposed numbers (the ADR leaves them to this ticket; the owner ratifies):

| limit | proposal | basis |
|---|---|---|
| `first` default / maximum | 20 / 100 | default matches a2kay's list default; the maximum alone allows 1M objects at depth 2, so it needs the cost cap |
| cost budget | 10,000 estimated objects per request (about 50 ms of event loop at 5 us per object) | measured CPU; resolver I/O not included |
| alias cap | 50 | 5 ms parse + validate; 5000 aliases cost 0.5 s |
| depth | 8 | validation cost is flat, so this is a readability and cost-multiplier guard; the deepest real link or parent path in the ontology was not measured |
| timeout | 10 s | **not measured**: a2kay `find` latency was not run |

## Contradictions and changes for the owner (not decided here)

1. **ADR 0040 decision 7 and hook (b).** Visibility "rides the request context", but an in-process call has none, so a2kay resolves it as `cli`
   (full visibility). The hook cannot be a bare "call the verb"; it must let the app set the call context. This ties hook (b) to the decision
   in ticket shelf-dq9j.2 (shape of hook (a)) and changes the scope of ticket shelf-dq9j.4. Corrected after a check (ruled by the owner: normal visibility by default; the hook takes the context from the app): a call through
   `server.call_tool`, as `/v1` makes it, enters a FastMCP `Context` with no session, so `resolve_call` gives principal `mcp:unknown` at normal
   visibility, not `cli`. Only a call with no `Context` at all (a verb function called directly) resolves as `cli` (full). `/v1` is therefore not a leak;
   its calls are audited as `mcp:unknown`. Probed with a throwaway FastMCP 3.4.4 script (not a2kay itself).
2. **Design note, shared filters.** `StringFilter` offers `in`, `isNull`, ranges. a2kay has no list or `in`, ranges only on datetime, int, float and
   ordered enums, `=` and `!=` on text, ids and links. Typed filters must be built per field from the operators the model says it supports, so the
   neutral model's `Field` gains an `operators` set (the spec's model lacks it).
3. **Names counts.** The ADR, spec and design say "0 of 42 kinds, 0 of 285 fields (the owner's vault)". The counts came from every ontology YAML in the a2kay
   checkout, not a live vault. Re-measured: 32 kind files, 27 distinct names, 260 fields, 116 enum values, still 0 invalid. The spec and design text is
   corrected; ADR 0040 does not carry the numbers.
4. **Cursor codec.** The design ledger lists "cursor codec + connection builders" in the shelf; with an opaque cursor passed through, only the
   connection builders are needed.
5. **Error marker (decision 10).** The ADR needs the verb's contract to name expected outcomes; none exists. `a2effect`'s `Refused` and `refusal_of`
   already turn listed error classes into values, so a marker can build on them instead of adding a second mechanism. Recommendation, not a ruling.
6. **Partial-success status.** The draft spec says 294 for data with errors; ADR 0040 decision 10 says "status follows GraphQL-over-HTTP". The
   transport ticket must pick 200 or 294 (and handle `application/json` clients); 294 is the spec's SHOULD but may be mishandled by caches and tooling.
7. **No maximum `limit` in a2kay.** The required `first` maximum is the only backstop; the adapter should also cap what it passes to `find`.

## Plan impact

- Batch backlink read (already a ticket deliverable, shelf-dq9j.10): confirmed needed and not satisfiable with `where`.
- Ticket shelf-dq9j.4 (hooks) must carry the call-context question; ticket shelf-dq9j.2 (hook shape) can now be decided with item 6 in hand.
- Ticket shelf-dq9j.3 (loader) chunks into the callback's cap: for a2kay `read` the cap is 20 refs, for `find` queries 10.
