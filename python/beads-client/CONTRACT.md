# beads-client

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

`Bd(actor, cwd, exe, timeout, run, lock_retries)` runs `bd --actor <actor> <args> --json` through one injectable runner.
Every failure is a `BdError(kind, text, missing_sections)`; kinds: `not_found`, `not_claimable`, `precondition`, `lint`,
`malformed`, `missing_binary`, `timeout`, `version`, `other`. Reads return frozen `Bead`/`Comment`/`Dep` records and treat a
malformed reply as a fault, never as absence. `show(id)` requires exactly one matching record (a single object or
one-element array); an empty array is malformed. Only complete issue-absence diagnostics yield `None`; database/table
failures or mixed diagnostics remain errors. The structural `TaskReadClient` exposes this existing positional read only.

Omitted optional title, description and acceptance text default to `""`; omitted dependencies default to `()`.
Present values of those text fields must be strings; present dependencies must be an array of records with nonempty
target ID (`id` or `depends_on_id`) and relationship (`dependency_type` or `type`). Supplied dependency title/status/
close reason must be strings; omitted ones default to `""`. Relationship values are preserved without an allowlist,
including `parent-child`. Unknown extra fields remain tolerated. These consumed-field rules also apply to list/ready
through the same owning record decoder; mutation commands and unrelated optional fields are unchanged.

`beads_client.testing.FakeTaskReadClient(records=(), faults=...)` supplies an independent semantic read backlog.
Seed frozen `Bead` records and map requested IDs to typed `BdError` faults; faults override records, and `not_found`
means authoritative absence. Other faults persist across reads and preserve kind, text and missing sections. `reads`
records requested IDs; record snapshots are isolated from caller mutation. No runner or mutation method is involved.
`task_read_contract(make)` checks success, empty text, dependency preservation, absence, independent backlogs and typed
read failures against both this fake and `Bd` over a controlled Runner.

`ReadyReadClient` exposes the existing `ready(label)` read: the tracker's ready set in its own order, label-filtered, `[]`
when empty, `BdError` on any failure. `FakeTaskReadClient(..., ready=ids, ready_fault=...)` seeds readiness (never
computes it); ready ids must be unique seeded records, per-id `faults` apply to `show` only, `ready_reads` records labels.
`ready_read_contract(make)` checks both.

`update(..., if_assignee=, if_status=)` passes bd's fences; exit 13 is
`precondition`. `claim` and `unclaim` answer whether the bead changed hands. `sync` never raises for bd's refusal.

Executable acceptance: `tests/test_reads.py`, `tests/test_writes.py`, `tests/test_classify.py` over recorded bd 1.3.1 JSON in
`tests/fixtures/`, `tests/test_task_read.py` and `tests/test_ready_read.py` for the shared semantic contracts, and `tests/test_boundary_beads_client.py` (stdlib only, no consumer imported).

`beads_client.task_store.BdTaskStore(bd)` implements task-spec's `TaskStore` (`get` None only on authoritative absence, `all` including closed, `save` creates with the given id or replaces). A task is one bd issue: Why, Touches, Acceptance Criteria, Decisions and Open questions are `##` description sections (list items one line each, else `ValueError`); `trust` is metadata key `trust` (absent = proposed, unknown = `BdError("malformed")`); other sections survive a replace. `testing.FakeBdRunner` is the stateful bd the shared `task_store_contract` runs against (`tests/test_task_store.py`).

`NewBead.external_ref` and `Bd.find(external_ref=)` carry the key a tracker outside bd holds a bead under; bd keeps none unique, so a caller that needs one holder looks first and again after writing (`Bead.external_ref` is `""` when none). `reopen` is one atomic call and refuses a bead that is not closed (`precondition`); `close(..., if_status=)` fences first like `if_assignee`. `close` as a non-assignee is refused by bd; `force_close(bead, reason, *, if_assignee=, if_status=)` passes `--force` after the same fence. `history` returns the states a bead's title, description, acceptance criteria and status went through, oldest first. `Bead.comment_count` is bd's own count.
