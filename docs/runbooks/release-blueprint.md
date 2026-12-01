# Release blueprint

Before the tag, never after. Blueprint changes the verdict of every repository that adopts it.

1. `just check-all` green on main's tip.
2. `python3 -I tools/corpus_diff/corpus_diff.py` (base: the newest `blueprint-v*` tag, head: the working tree). It prints only the rows whose verdict
   moved, per repository of `.config/corpus-diff/corpus.toml`. Read every `passing -> failing`: each one is either a real gap the release now reports
   (say so in the CHANGELOG) or a false positive (fix the row first). A new row warns until the next audit (ADR 0018); one that fails
   here as a hard fail is a bug.
3. `python3 -I tools/consumer_smoke/consumer_smoke.py`: a throwaway worktree of a2kay's `origin/main` with its shelf sources pointed at this tree,
   then `blueprint gate test` (collect only) and `blueprint check` there; one line per command with its exit code. **A non-zero exit stops the
   tag**, and the failing or not-set-up rows are printed first, before the exit line.
   An engine break that still renders fine passes step 2 and fails here. Fix the engine (or the consumer first), then rerun.
4. Version files: `python3 -I tools/release_blueprint/release_blueprint.py bump X.Y.Z`. It edits `packages/blueprint/pyproject.toml`,
   `catalog/blueprint.toml` (`release`) and the CHANGELOG heading (`## Unreleased` becomes `## X.Y.Z`, or the heading is added), then runs `uv lock`
   and `uv run python tools/catalog/catalog.py`, so `uv.lock` and `catalog/README.md` are not left stale for the pre-push gate. Commit the result.
5. PR, merge, then, on the merge commit, `python3 -I tools/release_blueprint/release_blueprint.py tag X.Y.Z` (the annotated tag `blueprint-vX.Y.Z`; it refuses
   while HEAD does not declare X.Y.Z or a version file is uncommitted), then push the tag. The pre-push tag check
   (`tools/tag_check/tag_check.py`) fails if a tag holds another version than its name. Old tags are never moved or deleted.
6. Adoption by repositories is a separate step, with the diff from 2 as its list.
