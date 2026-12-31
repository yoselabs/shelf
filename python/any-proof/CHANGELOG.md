# any-proof — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `capture(feature, tip, points, repo, root, main=, runner=, env=, now=) -> Evidence` (writes `<root>/<feature>/<tip>/evidence.json`, schema `yose.evidence/1`); `status(evidence|None, dir|None, points, repo, tip, waivers=()) -> tuple[PointStatus]`; `stale_items(evidence, points, repo, tip) -> [item id]`; `latest(root, feature)`, `load(dir)`; `Point(acceptance, kind, command, scope, before, before_may_be_absent, timeout)`; `Kind` {test, command, screenshot, recording, look}; `State` {proven, failed, stale, unproven, waived, needs_look}; `Runner.run(argv, cwd, env, timeout) -> RunResult`; `Repo` {tree(commit, paths), merge_base, checkout}; `GitRepo(root, scratch, main)`; CLI `any-proof capture|status`
