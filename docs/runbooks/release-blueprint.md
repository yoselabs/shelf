# Release blueprint

Before merging a change that makes a rule stricter, run `just consumer-preview` (or `just consumer-preview --ref REF`). It applies the
candidate without verification, then forces the consumers' non-test gate steps, including lint and dependencies, without a gate test slot.
Any step “new with this release” → hold the change until after the release. Preview records (`<sha>.preview.json`) never authorize a tag.
Red replay and preview records compare failed steps against an untouched worktree of the same consumer commit; causes do not turn red green.

One command, from a clean branch that holds `origin/main`, with its `## Unreleased` notes written:

    uv run --project python just release-blueprint X.Y.Z --dry-run
    uv run --project python just release-blueprint X.Y.Z

It stops at the first red, tags only after every guard passed or qualified for reuse on the release commit, and never pushes. Then run what it prints: **push the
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
5. `just check-all`. The [suite reuse helper](../../tools/release_blueprint/suite_reuse.py) records a successful guard on a clean,
   unchanged commit in `.blueprint-replay/check-all-<sha>.json`. A previous pass in
   any worktree can replace this guard only for the release-only changes below. The reused guard still runs `uv lock --check` and
   `just test python/tests/test_catalog_release_is_current.py python/tests/test_release_inventory_is_current.py python/tests/test_tool_versions_export.py`.
   Red guards and dirty trees never record a pass; a skipped guard never creates another receipt.
   `test-all` uses eight workers only when load leaves eight CPUs and 8 GB is free; otherwise the configured workers or fewer.
6. `consumer_replay`: **a2kay only** by default, selected from `.config/consumer-replay/consumers.toml`, with the record in
   `.blueprint-replay/<sha>.json`. An original green trial from any worktree can be
   reused for release-only changes when the consumer set and every fetched `origin/main` commit still match. The new candidate must
   install and upgrade a2kay: plan, apply without verification, empty plan-after, moved pin; no gate steps. A failure or a
   consumer moving before recording runs the full trial. Success writes a green record with `reused_from`, accepted by the tag guard.
   Records without consumer commits and records already reused cannot be sources. `--fresh` forces the full trial; preview and custom
   consumer lists never reuse. A loaded machine only makes it slower: a step over 30 minutes warns and keeps running; the 4-hour hang
   limit stops it and leaves the record red.
   Other consumers remain available through repeatable `--consumer NAME` arguments; those trials write partial records and do not
   authorize a release. The tag guard requires the green a2kay result. `corpus_diff` still surveys the corpus.
7. `release_blueprint.py check`, then the annotated tags, all on that commit; `tag` still refuses without the green record.

Reuse permits only in-place changes with the same file mode: package versions and dependency floors raised to a bumped workspace
package's new version, corresponding catalog releases and catalog rows, package CHANGELOG text, workspace versions and those floors in
`uv.lock`, and a release inventory matching the new commit's manifests and policy. Every other change forces fresh guards, including
third-party lock versions, hashes or sources; added or deleted files; code; tools; tests; tool versions; source policy; and the justfile.
Both commands print whether they reused a pass or ran in full, with the reason. Check-all receipts, preview records and partial records
never authorize a blueprint tag: it always needs the exact commit's green trial record, original or qualified reuse.

After a red: fix, commit, rerun the same command. A version with no tag is not bumped again, and the inventory is re-emitted. Step output is
shown live and kept in `.blueprint-replay/release-<step>.log`. Once the tags are pushed, merge the branch as it is.
Adoption by repositories is a separate step, with the corpus diff as its list.

## By hand

`release_blueprint.py bump | emit | check | tag X.Y.Z` are the parts the command uses. For a package released without blueprint, bump and merge.
The post-merge hook tags missing package versions and pushes those exact tags from a clean main checkout at freshly fetched origin/main.
It excludes blueprint and packages in `.config/tag-check/allow.toml`; blueprint still requires the owner's release approval. Existing local
tags are left for manual inspection. `just tag-package NAME` or `--all-missing` tags manually and prints the push command; `--all-missing`
also excludes blueprint. Tag-check blocks only packages changed by the pushed branch since its merge base with origin/main; other findings
warn with the fix command. A push of only tags runs the tag check, not the code gate (`python/tools/tag_check/tag_check.py --tags`).
Old tags are never moved or deleted.
