# any-allowlist

**Stop letting whoever opens an issue spend your quota.** An allowlist of who may queue work, refused by default, read from the default branch's tip
through git: not the working tree, not the branch or pull request under review. An allowlist the asker can edit in the same request is not an allowlist.

**Default view:** `Allowlist(repo, "origin/main", ".factory/config.json").check(actor)` gives `Allowed` or `Refused` with a closed `Why`.

**Opt-ins:** none; the ref and the path are required, so nothing is assumed about which branch is the default.

```python
from git_porcelain import RealRepo
from any_allowlist import Allowed, Allowlist, Refused

repo = RealRepo(path, ambient=env)
repo.fetch()                                           # you keep the default branch's ref fresh, and you name it
gate = Allowlist(repo, "origin/main", ".factory/config.json")

def may_queue(actor: str) -> bool:                      # at intake ...
    return isinstance(gate.check(actor), Allowed)

# ... and again when the work starts: `check` reads the tip every time, so a name removed in between is refused at start.
match gate.check(actor):
    case Refused(why=why, detail=detail):               # why: NO_LIST, UNREADABLE, UNSUPPORTED_VERSION, EMPTY_LIST, NOT_LISTED
        log(detail)
```

## Rules

- **Refuse by default.** No ref, no file, unparsable JSON, a version other than 1, a malformed `users`, an empty list: every actor is `Refused`, never `Allowed`.
- **The tip, through git.** Only `repo.tree(ref)` is read. Nothing is read from disk, so an edit on a branch or in a checkout changes nothing.
- **Checked twice is two calls.** Nothing is cached; call `check` at intake and again at start (the early check saves work, the later one is the boundary).
- **A git failure raises** `GitUnavailable`; it is never a verdict. A caller that catches it must refuse.
- Logins match case-insensitively (GitHub's do). The file is `{"version": 1, "users": {"allowed": ["login"]}}`, the shape yosefactory's `.factory/config.json` uses.
- Needs a fresh ref: fetch before checking, and use a `RealRepo` whose ref reads are not stale (`memoize=False` when another process moves refs).

## Not here

Resolving which branch is the default, fetching it, who the actor is (the host's authenticated event, never a payload field), a workflow's early-out in shell, and other lists (branches, paths).
