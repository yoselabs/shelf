---
id: 0040
title: GraphQL is a surface of the verb registry, built by verbs-graphql
statement: Any verbs app gets POST /graphql from verbs-graphql: each opted-in verb is projected from its annotations; an optional resource model adds native types. Supersedes the GraphQL refusal in 0037.
concerns: [packaging, workflow]
status: proposed
decided_by: owner
updated: 2026-12-11
distilled_into: N/A — self-enforcing via the verbs-graphql golden-SDL, leak-matrix and parity tests (to be written)
---

# 0040 — GraphQL is a verbs surface; verbs-graphql builds it

Draft. **[proposed]** would mark a ruling that came from the session or the Fable opinion and is not yet ratified by the
owner; none remains. Ratified 2026-12-11: opt-in, the verb staging, names, enums, the two error channels, the limits list. Supersedes the line "Pure REST, JSON:API, GraphQL, tRPC, protobuf, OpenRPC" in 0037's Rejected list (GraphQL only).
Design: `docs/missions/verbs-graphql/design.md`.

## Context

0037 refused GraphQL: "no resource modelling wanted". That changed: any client may want typed entities with link edges,
filters and connections over one round trip. GraphQL **does not replace** the owner API (`/v1`, the `api` surface): both
are supported side by side, and a deployment may offer people either. No client is privileged.
First consumer: a2kay (kinds are runtime data: an ontology from YAML). **Reuse is the requirement** (owner, 2026-12-11):
every app is FastMCP-first on `verbs` and will need GraphQL beside HTTP. a2kay is the first consumer, never the shape:
a second app with no ontology gets a typed surface from one call and no adapter. The shelf holds the code; an app holds
only what is its own.

## Decision

1. **Package `verbs-graphql`**, depends on `verbs` and graphql-core. `verbs` stays free of GraphQL.
   `verbs` gains three small hooks and nothing else: (a) mount extra routes under the same `auth` wrapper as `app.api()`;
   (b) call a verb in-process through the guarded path (wire errors, audit, `read_only`, surface tags), no HTTP loopback, taking a call
   context from the app (the app sets principal and visibility; the package never picks a default that widens it);
   (c) a public read of its operations (today the private `_ops.operations`, the reader OpenAPI already uses).
2. **Two layers in one package.**
   - *Layer 1, generic, no adapter:* `await app.graphql(auth=...)` derives the schema from the registry alone. A
     read-only verb is a Query field, any other a Mutation field; pydantic parameters become input types, pydantic
     returns become object types, `Reply[T]` is `T`, overloads follow `_ops` naming, `a2effect` errors go into
     `extensions`; loose objects are a `JSON` scalar. It is a typed RPC surface: native for an app whose domain is
     its verbs, too weak for one whose domain is related resources (no edges, no connections, no batching, no identity).
   - *Layer 2, resource model, opt-in:* an app supplies resources (name, typed fields, edges to other resources,
     read callbacks `fetch`/`find`, optional create/update/delete verb names). Each becomes a native object type
     with edges, connections, typed `where`/`orderBy`, backlinks, per-resource create/update inputs. The model has two
     producers: *static* (pydantic classes marked as resources) and *dynamic* (a2kay's ontology at runtime). A verb
     bound to a resource leaves layer 1.
3. **Same port, async end to end:** `POST /graphql`, GraphQL-over-HTTP. Library: graphql-core (schema built in code at
   startup; Strawberry and Ariadne refused: static types fight runtime kinds).
4. **Mutations call the same verbs.** The package maps typed input to verb arguments; the verb stays the authority on
   semantics. `version` is `expectedVersion`; a conflict is a payload member (decision 10) with `currentVersion`; `validate_only`
   is `dryRun`; batch uses the verbs' own atomic `items`, never aliased mutations; absent and null stay distinct.
5. **Which verbs, staged (owner, 2026-12-11):** the `graphql` surface tag decides; the package lists no names. **`graphql`
   is opt-in:** a verb is on GraphQL only when its tag lists it. `verbs` defaults every verb onto every surface, so a verb
   added later would reach GraphQL (and every mutation) unreviewed; the default-open is refused. Owner: "for 2 ship entity
   and feedback first". Stages:
   1. *First release:* entity verbs and `feedback`.
   2. *Next stage:* ontology writes (register, update, delete type, constitution set).
   3. *After that:* the admin verbs `reindex`, `reconcile`, `run_job`, `sync`, each by its own explicit owner decision.
   `trust_vault` and `export_vault` stay out. Why staged: the admin verbs are tagged CLI-only in a2kay today, so MCP does
   not expose them, and GraphQL would give a logged-in caller more than MCP does; the opt-in tag makes adding them later
   free.
6. **Auth is the app's existing strategy; GraphQL adds none** (a2kay ADR 0066, decision 6). The server holds no token:
   the network is the boundary: loopback locally; in the homelab a private network behind a login (the MCP gateway
   with Google login, no published port). One `BrowserGuard` in front of the whole port covers MCP, API, UI and GraphQL;
   GraphQL mounts under that same guard and carries no token. `asgi-gate` token gates stay an optional per-app choice for
   a deployment with no proxy. A deployment that publishes the port with no login in front is outside the model, as it
   already is for MCP writes. Visibility follows the vault setting, not the caller (single owner).
7. **Sensitivity:** every link field is nullable even when required; counts and filters run inside the app's read
   callbacks, never in a resolver; visibility rides the request context into every loader. **Owner ruling (2026-12-11):** an
   in-process verb call made for GraphQL runs under a job-style principal with NORMAL visibility by default. A wider view
   (private, restricted) exists only through an explicit opt-in the app grants; GraphQL never defaults to the CLI's full
   visibility. Restricted-consent elicitation stays `consent_unavailable` over GraphQL, as on `/v1`.
8. **Schema is rebuilt atomically on an ontology change; the surface never vetoes the ontology.** The app's ontology
   code knows nothing of GraphQL. Each request pins its schema; the schema hash is returned in `extensions`. If a build
   fails for any reason, the ontology write still succeeds, the previous schema stays live, and the failure is reported as a finding the
   app surfaces.
9. **Names (owner):** type names derive deterministically from kind names; a collision (two kinds, a generated name
   such as `ProjectEdge`, a reserved name such as `Query`) gets a short suffix derived from the original name's hash, never
   from iteration order, so adding a kind never renames another. The reverse map and the original name in each
   description keep it from being silent. A build never fails on names. Enums on input and filters, plain
   strings on output (owner; legacy stored values must not fail a read).
10. **Two error channels, by rule (owner):**
    - *Payload member:* an expected domain outcome the caller is meant to branch on and the verb's contract names
      (`VersionConflict {currentVersion}`, not found on a lookup). A union member of the mutation or field payload.
    - *`errors[].extensions {code, type, http_status, detail}`:* everything else (defects, argument validation, limits,
      elicitation unavailable, anything untyped). Same vocabulary as problem+json.
    HTTP status follows GraphQL-over-HTTP, never the verb's `http_status`.
11. **Limits from day one (owner):** required `first` with a maximum, depth, cost estimate, alias cap, timeout.
    Introspection on. The numbers are unset; they are measured at the spec step.
12. **No multipart in GraphQL, serving every client:** uploads and downloads are a general need. Upload over HTTP and
    pass the attachment id to the mutation; download as a URL field on the object.
13. **Subscriptions:** none now; the schema builder and transport keep a seam for a Subscription root.

## Rejected

- **GraphQL inside `verbs`:** the dependency is small, but a graphql-core bump would cut a `verbs` tag for every consumer.
  The entity layer's internals import no `verbs`, so a later merge or split stays cheap.
- **Splitting HTTP out of `verbs` (`verbs-http`):** lazy imports already keep `import verbs` light; three tags per change.
  Split when a second projector forces it.
- **One field per verb with `JSON` args for entities:** the owner wants native types.
- **A token on mutations only, or a GraphQL-specific auth strategy:** the app already has one (decision 6); a second would split the security model.
- **GraphQL replacing `/v1`:** both stay; clients choose.
- **A surface that vetoes ontology writes:** couples a2kay's core to a projection.
- **Per-surface auth adapters, a2kay-specific code in the package, graphql multipart upload, enum output.**
- **Strawberry, Ariadne.**
- **A neutral model shaped by a2kay's ontology** (containers, inline kinds, time/summary, `ui`): only what a second,
  different app also needs goes into the package model; the rest is the adapter's.

## Risk, accepted

- ~6–8 generated types per kind (~300 for a 42-kind vault): shared scalar filters and thunked fields keep it down.
  Rebuild cost at pack scale is measured before "atomic after every write" is promised.
- A client that generates types from the schema sees them change with the ontology; the schema hash in `extensions` lets it detect that.
- An opt-in `graphql` tag means a verb must be listed on purpose: forgotten verbs are absent, not leaked.
- Nested backlinks are N+1 unless the app's `find` callback batches (a2kay: `graph_query` takes ≤10 `queries`).
- POST /graphql gets no ETag/304; the GET verbs keep that advantage for read-heavy views.

## Reuse proof (shape-proven rule)

The package's own tests carry two fixture apps, so the model is not a2kay-shaped by construction: an a2kay-like
ontology fixture (dynamic) and a small static app with no ontology, versions or sensitivity (books, authors, loans).
One schema builder passes both. A real third consumer closes the claim; until then it is unproven.

## History

- 2026-12-11: drafted after a grill with the owner and a Fable second opinion. Fable's name `ontology-graphql` was dropped:
  the package needs `verbs`' operation reader, invoke path, error classes and surface tags.
- 2026-12-11: owner corrections: GraphQL sits beside `/v1`, no privileged client; auth is a2kay's existing no-token network boundary (0066 decision 6); uploads and downloads serve every client; the ontology write is never vetoed by a build; `graphql` is opt-in; unratified rulings marked `[proposed]`.
- 2026-12-11: owner ratified opt-in, names, the two error channels and the limits list (numbers set at the spec step); decision 5 became three stages (entity + `feedback`, then ontology writes, then admin verbs one by one) because the admin verbs are CLI-only in a2kay today. Still `[proposed]`: enums on input and strings on output.
- 2026-12-11: owner confirmed enums on input and filters with plain strings on output; no `[proposed]` marker remains. The status stays `proposed` until the ADR as a whole is accepted.
- 2026-12-11: owner ruled on R0 item 6: an in-process call for GraphQL runs under a job-style principal with normal visibility; wider only by an explicit app opt-in; the hook takes the call context from the app. Cause: a2kay resolves a call with no request context as the CLI principal, which sees everything.
