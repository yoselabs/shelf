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
4. Version files: `uv run python -I tools/release_blueprint/release_blueprint.py bump X.Y.Z`. It edits `packages/blueprint/pyproject.toml`,
   `catalog/blueprint.toml` (`release`) and the CHANGELOG heading (`## Unreleased` becomes `## X.Y.Z`, or the heading is added), then runs `uv lock`
   and `uv run python tools/catalog/catalog.py`, then derives `packages/blueprint/src/blueprint/data/release_inventory.json`
   from tracked `packages/*/pyproject.toml` files and the packaged shelf rename/removal policy. Commit the regenerated inventory with the bump,
   lock and catalog. Hatch's `packages = ["src/blueprint"]` includes this data in the wheel. Content digests remain unknown (`null`)
   because this manifest projection does not enumerate tracked bytes.
   `tests/test_release_inventory_is_current.py` checks that the packaged inventory parses and records Blueprint's declared version.
   Other manifest facts can change between releases, with or without an Unreleased heading; full freshness is checked by `tag`.
5. Bump emits the inventory; run `uv run python -I tools/release_blueprint/release_blueprint.py emit` alone only to refresh it
   without a version change. It refuses unrecorded package removals and invalid policy.
   After merging concurrent package changes, run emit again and commit the refreshed inventory before tagging; tag refuses otherwise.
6. PR, merge, then, on the merge commit, `uv run python -I tools/release_blueprint/release_blueprint.py tag X.Y.Z` (the annotated tag `blueprint-vX.Y.Z`; it refuses
   while HEAD does not declare X.Y.Z, a version file is uncommitted, or the committed inventory differs from the committed manifests and policy),
   then push the tag. The freshness check reads the exact commit being tagged and names changed packages plus the emit command on refusal.
   Push it with plain `git push origin blueprint-vX.Y.Z`, hook installed: a push of only tags runs no code gate, only the tag check
   (`tools/tag_check/tag_check.py --tags`), which fails if a tag holds another version than its name (the whole gate would deadlock:
   main declares a version whose tag is the one being pushed). A push that also carries a branch runs the whole gate. Old tags are never moved or deleted.
7. Adoption by repositories is a separate step, with the diff from 2 as its list.
