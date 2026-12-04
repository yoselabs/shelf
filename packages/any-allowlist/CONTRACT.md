# any-allowlist

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

`Allowlist(repo, ref, path).check(actor)` reads `path` at git ref `ref` through git-porcelain's `Repo.tree` on every call and returns `Allowed` or
`Refused(why, detail)`. Refused by default: a missing ref or file (`NO_LIST`), an unreadable or wrongly shaped file (`UNREADABLE`), a version other than 1
(`UNSUPPORTED_VERSION`) and an empty list (`EMPTY_LIST`) refuse everyone; a good list without the actor gives `NOT_LISTED`. A git failure raises
`GitUnavailable` and is never a verdict. The file is `{"version": 1, "users": {"allowed": [login, ...]}}`; logins match case-insensitively.
