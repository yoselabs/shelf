# Release blueprint

Before merging a change that makes a rule stricter, run `just consumer-preview` (or `just consumer-preview --ref REF`). It applies the
candidate without verification, then forces the consumers' non-test gate steps, including lint and dependencies, without a gate test slot.
Any step “new with this release” → hold the change until after the release. Preview records (`<sha>.preview.json`) never authorize a tag.
Red replay and preview records compare failed steps against an untouched worktree of the same consumer commit; causes do not turn red green.

Write each change in a new `python/<name>/changes/<task-id>-<unique-slug>.md`: Markdown bullets, no version heading.
Pending notes live only in fragments; never hand-edit an `Unreleased` section. Use a fresh slug for each change.

One command, from a clean branch that holds `origin/main`, with its fragments written:

    uv run --project python just release-blueprint X.Y.Z --dry-run
    uv run --project python just release-blueprint X.Y.Z

It stops at the first red, tags only after every guard passed or qualified for reuse on the release commit, and never pushes. Then run what it prints: **push the
tags, then the branch**, open the PR, merge with a merge commit. In that order main never declares an untagged version, so `tag-check` stays
green for every other branch. Never merge a version bump before its tag is on origin. A red guard leaves main untouched.

In order:

1. Refuses `main`, a dirty tree, a HEAD without `origin/main`, a tag already on origin.
2. Versions: every package the gate runs (blueprint, gate-runner, gate-runner-python, their workspace dependencies) whose code differs from
   its version tag (comments and docstrings aside) gets the next minor, or `--package NAME=X.Y.Z`; floors between the released ones are
   raised; catalog, lock, tool versions and release inventory follow. Every releasing package's fragments are collected in filename order
   under `## X.Y.Z` in its `CHANGELOG.md`, then removed; one `release(blueprint): X.Y.Z` commit. A retry collects new fragments into the
   same version section without duplicating its heading.
3. `corpus_diff`: a row that now fails stops the run. Read each one: a false positive is fixed first, a real gap is named in the CHANGELOG
   (ADR 0018: the pin is the rollout, no warn state). Write `Affected repos: NAME, ...` in a new blueprint fragment; the retry collects it.
   Rerun with the `--accept-moves DIGEST` it printed. A repo it could not judge is red.
4. `consumer_smoke`: a2kay's `origin/main` on this tree; an engine break that still renders is found here.
5. `just check-all`, with `BLUEPRINT_RELEASE_CHAIN=blueprint-vX.Y.Z` when the guard runs. The
   [suite reuse helper](../../tools/release_blueprint/suite_reuse.py) records a successful guard on a clean,
   unchanged commit in `.blueprint-replay/check-all-<sha>.json`. A previous pass in
   any worktree can replace this guard only for the release-only changes below. The reused guard still runs `uv lock --check` and
   `just test python/tests/test_catalog_release_is_current.py python/tests/test_release_inventory_is_current.py python/tests/test_tool_versions_export.py`.
   Red guards and dirty trees never record a pass; a skipped guard never creates another receipt.
   A failed guard can still retain passed test suites and failed test IDs for the next attempt; details below.
   `test-all` uses eight workers only when load leaves eight CPUs and 8 GB is free; otherwise the configured workers or fewer.
6. `consumer_replay`: **a2kay only** by default, selected from `.config/consumer-replay/consumers.toml`, with the record in
   `.blueprint-replay/<sha>.json`. An original green trial from any worktree can be
   reused for any commit with identical installed content when the trial configuration, consumer set and every fetched `origin/main` commit still match. The new candidate must
   install and upgrade a2kay: plan, apply without verification, empty plan-after, moved pin; no gate steps. A failure or a
   consumer moving before recording runs the full trial. Success writes a green record with `reused_from`, accepted by the tag guard.
   Records without consumer commits and records already reused cannot be sources. `--fresh` forces the full trial; preview and custom
   consumer lists never reuse. A loaded machine only makes it slower: a step over 30 minutes warns and keeps running; the 4-hour hang
   limit stops it and leaves the record red.
   Other consumers remain available through repeatable `--consumer NAME` arguments; those trials write partial records and do not
   authorize a release. The tag guard requires the green a2kay result. `corpus_diff` still surveys the corpus.
7. `release_blueprint.py check`, then the annotated tags, all on that commit; `tag` still refuses without the green record.

Trial content is every Git entry's path, mode and blob under each Python workspace member, except its `tests/` folder and
`CHANGELOG.md` and Markdown fragments directly in `changes/`; current member wheels ship none of these.
Other files, including nested `src/.../changes/` data, still count. Entire member manifests, docs, templates and data count conservatively.
Also counted: the workspace's `uv.lock`, `.python-version`, `uv.toml`, its pyproject's `project`, `build-system` and `tool.uv`
tables, declared Node workspace folders' whole trees, `.config/consumer-replay/`, and every entry under the workspace's
`tools/consumer_replay/`, `tools/release_blueprint/`, `tools/changelog/` and `tools/workspace/` (the workspace helper is a package folder).
Unreadable inputs require a full trial. Version declarations count: bump first, trial the bumped commit, then tag.
Unrelated shelf settings and tools outside those trial tool folders do not count.

Whole-guard (check-all) reuse separately permits only in-place changes with the same file mode: package versions and dependency floors raised to a bumped workspace
package's new version, corresponding catalog releases and catalog rows, package CHANGELOG text, workspace versions and those floors in
`uv.lock`, and a release inventory matching the new commit's manifests and policy. Every other change forces these guards to run, including
third-party lock versions, hashes or sources; added or deleted files (including collected fragments); code; tools; tests; tool versions;
source policy; and the justfile.
Both commands print whether they reused a pass or ran in full, with the reason. Check-all receipts, preview records and partial records
never authorize a blueprint tag: it always needs the exact commit's green trial record, original or qualified reuse.

After a red: fix, commit, rerun the same command. A version with no tag is not bumped again, and the inventory is re-emitted.
The guard sequence starts again: corpus diff and consumer smoke rerun; check-all and consumer replay use their reuse rules above.
Within a running check-all, unfiltered workspace `test-all` uses separate release evidence:

- Passed suites with the same nonempty planner key → skipped. Suites without a key → scheduled again.
- Same clean HEAD and toolchain identity as the preceding attempt → a completely executed failing suite retries only its failed test IDs.
  A successful retry earns the original suite's receipt. Collection/plugin failures, early stops and incomplete lanes prevent affected
  suites from narrowing to failed IDs; those suites run in full. An outer runner stop clears the retry file.
- Evidence lives in `.blueprint-replay/blueprint-vX.Y.Z/<identity>/<sha>/`: `receipts.json`, `retry.json`, and `coverage`.
  Same-commit coverage accumulates across attempts; once tests pass, the floor is judged again. A floor failure need not rerun passed keyed suites.
  Missing coverage clears that commit's suite receipts and failed-ID retries when a floor is configured.
- A different commit gets separate coverage and drops failed-ID retries. Passed suite keys can be inherited within the chain and identity;
  with a floor configured, inheritance requires an earlier full coverage pass at least as high. If any planned key is inherited, the command
  reports coverage incomplete, names the last full pass, skips the current commit's floor, and can succeed. This suite reuse is based on
  planner keys, not the release-only diff check above; it also applies after code changes when some keys remain unchanged.

Release reuse assumes serial attempts: the chain's last-attempt markers, retry files and coverage have no lock spanning an attempt.
Toolchain identity hashes Python's version, executable path and platform, installed distribution names and version metadata, plus
`PYTEST_ADDOPTS`, `PYTEST_PLUGINS`, `PYTEST_DISABLE_PLUGIN_AUTOLOAD`, `COVERAGE_RCFILE` and `COVERAGE_PROCESS_START`.
It does not hash installed tool contents: a tool edited in place without a metadata change can retain its identity.
Clean HEAD is checked before and after tests; a detected change discards that commit's release evidence and fails the attempt.
Transient edits restored between those checks are not detected. A dirty starting tree disables release reuse; explicit pytest arguments
also disable it. Version-only suite reuse is intentional: an unchanged planner key can retain a pass without a new coverage judgment.
Ordinary `just test-all` without the release-chain marker still ignores suite receipts.

Step output is shown live and kept in `.blueprint-replay/release-<step>.log`. Once the tags are pushed, merge the branch as it is.
Adoption by repositories is a separate step, with the corpus diff as its list.

## By hand

`release_blueprint.py bump | emit | check | tag X.Y.Z` are the parts the command uses. For a package released without blueprint:
write its fragment, bump its version and catalog release, then collect before the release commit and merge:

    python3 -I python/tools/changelog python/<name> X.Y.Z

The collector uses the same code as blueprint's release train and changes no version files. Commit the resulting changelog and fragment
deletions with the version bump. The tag tool refuses an introducing commit with uncollected fragments or handwritten `Unreleased` notes;
it cannot repair a commit already merged. Packages with no notes get an empty version heading.
The post-merge hook tags missing package versions and pushes those exact tags from a clean main checkout at freshly fetched origin/main.
It excludes blueprint and packages in `.config/tag-check/allow.toml`; blueprint still requires the owner's release approval. Existing local
tags are left for manual inspection. `just tag-package NAME` or `--all-missing` tags manually and prints the push command; `--all-missing`
also excludes blueprint. Tag-check blocks only packages changed by the pushed branch since its merge base with origin/main; other findings
warn with the fix command. A push of only tags runs the tag check, not the code gate (`python/tools/tag_check/tag_check.py --tags`).
Old tags are never moved or deleted.
