# Release blueprint

Before merging a change that makes a rule stricter, run `just consumer-preview` (or `just consumer-preview --ref REF`). It applies the
candidate without verification, then forces the consumers' non-test gate steps, including lint and dependencies, without a gate test slot.
Any step “new with this release” → hold the change until after the release. Preview records (`<sha>.preview.json`) never authorize a tag.
Red replay and preview records compare failed steps against an untouched worktree of the same consumer commit; causes do not turn red green.

One command, from a clean branch that holds `origin/main`, with its `## Unreleased` notes written:

    uv run just release-blueprint X.Y.Z --dry-run
    uv run just release-blueprint X.Y.Z

It stops at the first red, tags only after every guard passed on the release commit, and never pushes. Then run what it prints: **push the
tags, then the branch**, open the PR, merge with a merge commit. In that order main never declares an untagged version, so `tag-check` stays
green for every other branch. Never merge a version bump before its tag is on origin. A red guard leaves main untouched.

In order:

1. Refuses `main`, a dirty tree, a HEAD without `origin/main`, a tag already on origin.
2. Versions: every package the gate runs (blueprint, gate-runner, gate-runner-python, their workspace dependencies) whose code differs from
   its version tag (comments and docstrings aside) gets the next minor, or `--package NAME=X.Y.Z`; floors between the released ones are
   raised; catalog, changelog heading, lock, tool versions and release inventory follow; one `release(blueprint): X.Y.Z` commit.
3. `corpus_diff`: a row that now fails stops the run. Read each one: a false positive is fixed first, a real gap is named in the CHANGELOG
   (ADR 0018: the pin is the rollout, no warn state). Rerun with the `--accept-moves DIGEST` it printed. A repo it could not judge is red.
4. `consumer_smoke`: a2kay's `origin/main` on this tree; an engine break that still renders is found here.
5. `just check-all`.
6. `consumer_replay` (owner ruling 2026-12-22: no blueprint tag without a green record): every consumer of
   `.config/consumer-replay/consumers.toml`, record in `.blueprint-replay/<sha>.json`. A loaded machine only makes it slower: a step over 30 minutes warns and keeps running; the 4-hour hang limit stops it and leaves the record red.
7. `release_blueprint.py check`, then the annotated tags, all on that commit; `tag` still refuses without the green record.

After a red: fix, commit, rerun the same command. A version with no tag is not bumped again, and the inventory is re-emitted. Step output is
shown live and kept in `.blueprint-replay/release-<step>.log`. Once the tags are pushed, merge the branch as it is.
Adoption by repositories is a separate step, with the corpus diff as its list.

## By hand

`release_blueprint.py bump | emit | check | tag X.Y.Z` are the parts the command uses. A package released without blueprint: bump, then
`just tag-package NAME` or `--all-missing` after the merge (it never pushes). A push of only tags runs the tag check, not the code gate
(`tools/tag_check/tag_check.py --tags`). Old tags are never moved or deleted.
