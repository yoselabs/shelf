# any-land

**Stop merging parallel work by hand.** Tasks commit in their own checkouts and submit a commit; `any-land` merges each one onto a feature branch in
its own clone, checks the result, and moves the branch only to a commit that passed. It never writes to the source repository, a remote or a pull request.

Default view: `Integrator(root, source, checks, ambient=..., identity=...)`, `open_feature(id, base_from)` (`base_from` is a repository you pin, never a slot's), `submit(feature, task, head, started_from, ref)`,
`step(now)` to run one pass, `status(feature, open_tasks=())` to ask whether the feature is complete.
Opt-ins: `CommandChecks` runs the policy's argv (exit status is the verdict) or your own `Checks` that names failing tests (enables the flaky rerun and
cheaper bisect); `revert`, `revert_with_dependents`, `sync`, `pause`/`resume`, `close_feature`; `any_land.testing.RuleChecks` as a test double.

The policy is a file on the base commit, `.config/yose-integrate.toml` (`enabled`, `quick`, `full`, `full_interval_s`, `ask`, `tests`); a task cannot change it.

## Guarantees (each has a test)

1. The branch tip moves only to a commit whose quick check passed (red leaves it where it was).
2. The commit that was checked is the commit the branch points at.
3. Every merge is a first-parent merge commit with `Feature:`, `Task:` and `Integrated-by:` trailers.
4. If a pair fails together, the later of the two loses; the earlier merges.
5. A conflict or a red leaves the tip alone and hands back a candidate commit (conflict markers committed) under `refs/yose/integrate/...`.
6. A round takes everything queued, with one check for the chain; a second driver finding the round lease busy gets `RoundBusyError`.
7. Submitting the same head twice is one submission; a newer head for a task supersedes the older.
8. A kill at any point loses nothing and moves nothing: the branch moves by compare-and-swap, the queue is the journal.
9. `complete` needs no open tasks, an empty queue, no suspects, and a full-check receipt for the tip's own tree.
10. Paths the policy asks about, and the policy file itself, are held; test edits are flagged.
11. A failure report is saved beside the journal and referred to, never copied into an event.
12. A failure that passes when only the failed tests rerun is `flaky`, not blame.
13. It has no remote and writes nothing outside its own root.
14. The base branch and the policy come from the repository you name in `open_feature`, not from the source repository's branches.
15. An unreadable repository is one clear `SourceUnreadableError`, not a stack of git errors.

## When checks run

Quick check once per merge round; the full check at most once per tip, when the queue is quiet or `full_interval_s` has passed, and always before `complete`.
A full check that fails is bisected over the merges since the last green; the culprit becomes a suspect and is repaired by a new task attempt or `revert`
(a new commit on top, never a rewrite). `sync` queues a merge of the base branch like any other submission.

Every outcome event (`merged`, `conflict`, `red`, `held`) carries `task`, `head` and `submission`.

## What is left to the caller

A check runs in a throwaway repository under `<root>/check/` with no link back to the integrator's clone, but it is still a process of the same user. `CommandChecks` runs unboxed, so a caller that does not trust the branch passes its own boxed `Checks` and keeps `<root>` (the clone and the journal live there) out of the box. Task names starting with `@` are reserved. Each check pays for a fresh `git init` and a fetch of the commit and the base branch; not measured on a large repository.
