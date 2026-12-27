# Release blueprint

Before the tag, never after. Blueprint changes the verdict of every repository that adopts it.

1. `just check-all` green on main's tip.
2. `python3 -I tools/corpus_diff/corpus_diff.py` (base: the newest `blueprint-v*` tag, head: the working tree). It prints only the rows whose verdict
   moved, per repository of `.config/corpus-diff/corpus.toml`. Read every `passing -> failing`: each one is either a real gap the release now reports
   (say so in the CHANGELOG) or a false positive (fix the row first). A new row fails a repo from its next pin bump (ADR 0018: the pin is the rollout, no warn state exists); say so in the CHANGELOG. One that fails
   here as a hard fail on a pinned consumer is a bug.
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
5. Bump emits the inventory as its LAST step, so a bump never leaves it stale; run `uv run python -I tools/release_blueprint/release_blueprint.py emit`
   alone only to refresh it without a version change (it refuses unrecorded package removals and invalid policy). Another package moving
   after the bump (concurrent merges) makes the committed inventory stale: `emit` again, commit.
   **Check before the PR and again before the tag:** `uv run python -I tools/release_blueprint/release_blueprint.py check X.Y.Z`. Read-only; it
   lists EVERY failure at once, each with the command that fixes it: HEAD declares X.Y.Z, version files committed, inventory fresh against the
   committed manifests, CHANGELOG `## X.Y.Z` heading, catalog `release`, and no `blueprint-vX.Y.Z` tag locally or on origin. Exit 0 prints
   `ready to tag`. The order bump, emit, check, tag is thereby enforced at the first step, not by whichever fails last.
6. PR, merge, then, on the merge commit, `check X.Y.Z` again, then `uv run python -I tools/release_blueprint/release_blueprint.py tag X.Y.Z` (the annotated tag
   `blueprint-vX.Y.Z`; it refuses, naming the fix command, while HEAD does not declare X.Y.Z, a version file is uncommitted, or the committed
   inventory differs from the committed manifests and policy), then push the tag. The freshness check reads the exact commit being tagged and names changed
   packages plus the emit command on refusal.
   Push it with plain `git push origin blueprint-vX.Y.Z`, hook installed: a push of only tags runs no code gate, only the tag check
   (`tools/tag_check/tag_check.py --tags`), which fails if a tag holds another version than its name (the whole gate would deadlock:
   main declares a version whose tag is the one being pushed). A push that also carries a branch runs the whole gate. Old tags are never moved or deleted.
   **Any other package** released in the same merge (or merged earlier without a tag: any-dev, stream-proc, 2026-12-20) is tagged after the merge with
   `python3 -I tools/tag_package/tag_package.py NAME` or `--all-missing` (`just tag-package --all-missing`): it finds the commit on `origin/main` that introduced the
   version (first parent, the merge commit), makes the annotated tag `NAME-vX.Y.Z` there, checks it as the tag-only push does, skips a
   package already tagged on origin, refuses on a tree with uncommitted tracked changes, and prints `git push origin NAME-vX.Y.Z`; it never pushes.
   An untagged merge otherwise blocks every later, unrelated gate through `tag-check`, whose failure line names this command.
7. **Replay record (owner-ruled 2026-12-22): no blueprint tag without a green one.** Run it on the commit to be tagged, before step 6 tags:
   `python3 -I tools/consumer_replay/consumer_replay.py` (`--ref` defaults to HEAD, `--root` to `~/Workspaces`). For each consumer of
   `.config/consumer-replay/consumers.toml` (fda-docs-agent, ogy, a2kay) it makes a throwaway worktree of the consumer's `origin/main`, then with the
   candidate engine: plan, `apply --approve DIGEST`, plan empty and a shelf pin on the candidate tag, then the consumer's own `just check`
   (minutes per consumer). The candidate is tagged only in a scratch clone of this repo; a scratch `XDG_CONFIG_HOME` git config rewrites the
   shelf's github URL to that clone, so nothing is pushed or tagged for real. A loaded machine only makes it slower: a step over 30\n   minutes warns and keeps running; the 4-hour hang limit stops it and leaves the record red. Every deviation, a consumer missing on this machine included, is a
   flag in `.blueprint-replay/<sha>.json` (git-ignored) and makes the record red. `release_blueprint.py tag` refuses a commit without a green record
   and prints the flags. Fix the engine or the consumer, rerun; never tag past a red one.
8. Adoption by repositories is a separate step, with the diff from 2 as its list.
