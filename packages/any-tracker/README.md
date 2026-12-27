# any-tracker

**Stop caring which tracker holds your tasks.** Say which tasks you want, read which the tracker holds, and get a plan of creates,
rewrites, closes, reopens and warnings; apply it through any tracker that keeps an external ref. The plan is a pure function; every
write carries the state it was planned from, so a stale read fails loudly instead of making a duplicate.

**Default view:** `plan(wanted, held)` then `apply(tracker, plan)`; each `Done.line` is one line of the sync's log.

**Opt-ins:** `Policy` (never create, leave tasks no item names, reopen instead of warn); `any_tracker.beads.BeadsTracker` (the `beads` extra brings beads-client); `any_tracker.github.GitHubTracker` (GitHub Issues through the signed-in `gh` CLI); `Dispatch` (ready, claim, renew, release, close-if-still-held; `BeadsTracker` only, over bd leases); `any_tracker.testing` (`FakeTracker`, `tracker_contract`, `FakeDispatch`, `dispatch_contract`).

```python
from any_tracker import Item, apply, plan
from any_tracker.beads import BeadsTracker
from beads_client import Bd

tracker = BeadsTracker(Bd("sync", cwd=repo, env=os.environ))
wanted = [Item("kb:a/b", "Build a/b", "what, why, how, when", labels=("kb",), acceptance="a/b builds and its tests pass")]
steps = plan(wanted, tracker.list("kb"))          # no I/O in plan: held is plain data
for done in apply(tracker, steps):                # ApplyError on a stale or failed write, or after every key_held; what landed is in .done
    print(done.line)                              # "create t-1 kb:a/b"
```

## Outcomes of `plan`

| wanted | held | step |
|---|---|---|
| owed | none | `Create` (not under `Policy(create=False)`) |
| owed | open, text differs | `Rewrite` |
| owed | closed only | `Warn("closed_owed")`, or `Reopen` under `Policy(closed_owed="reopen")` with one closed holder |
| done (`owed=False`) | open | `Close`, the text refreshed first when the item has a title and it differs |
| none | open | `Close` (a comment says why when the task was touched); none under `Policy(absent="leave")` |
| any | two open on one key | `Warn("duplicate_key")`, nothing written |
| none | labelled, no key | `Warn("unkeyed")` |

A task is the same when the fingerprint of its title, body and acceptance is (`Item.acceptance`: what must be true for the task to be done, written by the caller; required on any item with a title). `Held.touched`: claimed, in progress, or holding a comment.

## GitHub Issues

```python
from any_tracker.github import GitHubTracker

tracker = GitHubTracker("owner/name")        # every call names the repository; the current directory's git remote is never read
```

| rule | behaviour |
|---|---|
| Key | The first body line, `<!-- any-tracker:key=<key> -->`; the caller's body follows, then `<!-- any-tracker:acceptance -->` and the acceptance. Issues without the marker, and pull requests, are not tasks. A key holding `-->` or a newline is refused. |
| Fence | `Held.version` is (state, assignees). GitHub has no compare-and-set on an issue, so a write is a fresh read, a compare, then the write: a change landing in that one round trip is not caught. |
| Lag | GitHub's issue list shows a write 2 to 5 s late (measured 2026-12-15). Issues this instance wrote are read by number, so its own creates, closes and comments show at once; another process's writes show when the list catches up. A create looks the key up before and after, so two processes creating one key within seconds can both succeed. |
| Close reason | A comment `closed: <reason>` written before the close; read back as `Held.close_reason`. |
| History | REST keeps none for an issue's text, so each text written adds a hidden revision comment; `history` reads them. |
| Touched | Assigned, or a comment the adapter did not write (its own end in `[any-tracker]`). |

`FakeGitHub` is an in-memory `gh` (two issues to a page). The live lane runs the contract against a throwaway repository: `ANY_TRACKER_GITHUB_REPO=owner/name uv run pytest packages/any-tracker -k real_throwaway` (it creates and closes issues there; never point it at a repository whose issues matter).
