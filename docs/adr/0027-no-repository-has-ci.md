---
id: 0027
title: No repository has GitHub Actions CI; the local gate is the gate
statement: The local gate is the gate; one post-merge image delivery workflow is standard for image-shipping repos (ADR 0044). Other GitHub workflows require an owner-approved exception.
concerns: [gate, workflow]
status: accepted
decided_by: agent
updated: 2026-12-30
distilled_into: blueprint gate.no-ci; the pre-push hook running `just check`; the integration-branch working rule below
---

# 0027 — No repository has GitHub Actions CI

## Decision

- **Amended 2026-12-30 (owner-approved Docker standard, ADR 0044):** a repo that ships an image has one GitHub workflow
  after merge to main to build, start, scan and publish linux/amd64 images. Fixable high/critical findings block publication
  unless the owner allows one through with an expiry. `blueprint image yes` records the owner's approval and renders the
  workflow; `gate.no-ci` accepts exactly that render. Unopted and hand-written workflows retain the per-file exception
  below. The local gate remains required.

- **Amended 2026-11-23 (owner: "No CI is not a must. It's up to the solution to decide. Home lab needs CI"):** no CI is the default, not a
  ban. A repo that needs a workflow (a deploy, an image build) excuses it per file with an `[[override]] id = "gate.no-ci"`, a scope, a
  reason and an expiry; `gate.no-ci` then passes and names it. The shelf itself still holds none.

- Apart from that image delivery workflow, no repository has GitHub Actions configuration: no `.github/workflows/*.yml|yaml`, no composite action under
  `.github/actions`. This holds for the shelf and for every consumer app.
- The gate is `just check` (native, one way), run by the pre-push hook on the
  tree being pushed. `just check-all` is run locally before a release tag.
- No hook runs the gate on a merge or pull: a green gate records its tree and no later run repeats it (one gate per tree,
  `tests/test_one_gate_per_tree.py`). The gap: two branches each green, merged with GitHub's merge button, give a tree on main no gate saw.
  **Working rule:** a merge into main goes through a local integration branch (`integ/batch-N`) that is pushed, so the pre-push gate runs
  on the merged tree; main is then fast-forwarded to it. Never merge with the GitHub button.
- Blueprint enforces it: `gate.no-ci` fails when a repo holds Actions configuration. Its remedy is to delete the files. A duty a
  workflow carried that is not CI (image publish, deploy, scheduled evals) moves to a local command or waits for an owner decision; it
  is never kept in a workflow.
- Every blueprint row that only existed to judge CI is gone: `gate.ci`, `gate.ci-no-manifest-edit`, `gate.ci-green`, the python-uv
  `python-range-tested`, `python-ci` and `uv-ci` (the image half of `uv-ci` lives on as `uv-images`), the framework `ci` roles, the
  dockerfile `ship-smoke` row, and the facts read from workflow files (`ships-image`, `deployed`, `scheduled-jobs` are traits the agent
  classifies).
- Onboarding creates no workflow without the owner's recorded image-delivery approval (ADR 0044).
- The macOS-only `stream-proc` probe (libproc through ctypes) runs in the native gate with the other tests.

Why: waiting for CI blocked merges for 5 to 15 minutes after the same gate had already passed locally and in the
push hook; the owner builds and merges from machines that run it. On 2026-11-20 the owner extended that from the shelf to every repository.

## Rejected

- Keep CI as advisory: a red job nobody waits for is noise, and it still costs a run per push.
- Keep only the macOS job: the gate now runs on the Mac itself, so a job would repeat it.
- A per-repo override of the no-CI rule: the policy is the owner's, not each repo's; a repo that wants a workflow asks the owner.

## History

- 2026-12-30: owner approved the single post-merge image delivery workflow in ADR 0044; the earlier blanket workflow rule
  is narrowed for repos shipping images. Part 2 implements the workflow and exact-render allowance after a recorded yes.

- 2026-11-04: decided by the owner for the shelf ("remove ci workflow, I approve it. we don't want to wait for ci").
- 2026-11-05: the container gate is gone (Docker purged: 10-minute image builds, disk pollution); `just check` runs natively on the Mac, one way. Linux and Windows return later as matrix legs, not gate modes.
- 2026-11-19: added the post-merge gate (removed 2026-12-19, see below): a GitHub squash merge pulled into `main` was red on a clean diff (stale generated READMEs), because no gate ever ran on the merged tree.
- 2026-11-20: widened from "the shelf has no CI" to "no repository has GitHub Actions CI" (owner policy). `gate.ci` (which required CI and was overridden here) is inverted into `gate.no-ci`.
- 2026-12-19: the post-merge gate is gone (PR 535): it ran the whole gate on every merge and pull, repeating a tree the push had already gated. It could never undo a merge anyway.
- 2026-12-20: amended to match the code (owner answered yes to decision card D24, option A: accept the removal, add the integration-branch working rule). Edited by an agent, so `decided_by` reads `agent` until the owner re-signs the file. Risk accepted: main can be red between a GitHub-side merge and the next push; revisit if main is found red twice with nobody noticing.
