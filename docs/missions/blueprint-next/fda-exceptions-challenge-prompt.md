# Prompt: challenge and remove fda-docs-agent's blueprint exceptions

Paste this into a new session started in the shelf repo.

---

You work on `yoselabs/shelf` (blueprint lives in `packages/blueprint`, rules in `AGENTS.md`). Target consumer: `iorlas/fda-docs-agent` (local main checkout `/Users/iorlas/Workspaces/fda-docs-agent`: never edit it; use your own git worktree and a PR).

## Owner stance (his words, 2026-12-21)

"I would not allow any overrides except maybe some cases when blueprint doesn't lay properly onto the shape of what we're building." "We need to make things proper." On the test-guard wrappers: "Maybe we need to rewrite the code so that it would work like that." Refuse the frontend guard wrappers.

So: every exception is guilty until proven otherwise. For each one decide one of:
1. **Fix the consumer** (rewrite the code so the blueprint row passes as rendered).
2. **Fix blueprint** (the row or the rendered recipe does not fit a real shape; fix generically in shelf, failing test first, release, then re-apply). Nothing repo-specific in blueprint.
3. **Keep as a real exception** only when blueprint cannot fit the shape and a generic fix is not worth it. The owner decides this one; you never write `decided_by = "owner"`.

Session rule: a failure applying blueprint to a project is a BLUEPRINT defect. No shims, no temporary paths, no patching the consumer around blueprint.

## The exceptions (11 listed here plus 3 more in the corrections below; fda `.config/blueprint.toml` on origin/main; all `decided_by = "agent"`, expire 2027-01-31)

| # | id / scope | what it does today | owner view | first hypothesis to test |
|---|---|---|---|---|
| 1 | override `gate.recipe-shadowing` / `frontend::build` | Bundle is committed into the shipped skill; gate builds into a temp dir and diffs against the committed files (`frontend/scripts/build_stamp.py --verify`) | unsure it is needed | The modes exist: `[[tool.blueprint.gate.generated]]` (outputs = ["backend/ui"]) and `[[module]] build`. Gap is that `build-check` cannot carry the extra `BUILD` stamp file and no remediation names either. Try the existing feature first; stop committing the bundle only if that fails. |
| 2 | override `gate.recipe-shadowing` / `test` | `just test` runs `python3 -B tools/guard.py --max-rss-mb 6000 --timeout-active 900 --max-idle 3600 -- uv run blueprint gate test` (memory and wall-clock cap; a jsdom suite reached 130 GB on 2026-12-18) | unsure, "rewrite the code" | The 130 GB incident was a jsdom (Node) suite; this recipe is the Python suite (peak 1918 MB, 65 s) and gate-runner already stops a hung tree on wall and idle time. Treat like #3-6: delete unless a Python memory number exists. The generic cap is bead shelf-81y4.3. Separately find why jsdom allocated 130 GB. |
| 3-6 | override `gate.recipe-shadowing` / `frontend::lint`, `::types`, `::deps`, `::arch` | Same guard wrapper copied onto four frontend steps | **refuse** | The incident was a test suite, not lint/types/deps/arch. Delete the four overrides and the wrappers. |
| 7 | override `detection` / `backend/tests` | `.sh` files under `backend/tests` are the backend's check scripts run by pytest; at three folders deep they switch on the shell standard (shfmt, shellcheck, bats) | "What the hell?" | Why do tests ship shell scripts? Either move or rewrite them (Python), or blueprint's detection needs a generic notion of fixtures versus tooling. Pick by evidence. |
| 8 | override `hooks.no-tests-at-commit` | Commit hook is `just test` = `blueprint gate test` (incremental, cached by inputs) | skeptical | Dead: the row already allows `just test`. Delete the override (verified: removing it still gives 113 pass, 0 fail). |
| 9 | override `gate.clean-clone` | Cold gate ~160 s versus budget; Node suites (90 s) and style ledger (57 s) run serially in `check-extra` | **refuse** | Make the gate fast (run the Node steps beside the others) and record a real `clean-clone-seconds` budget. Nothing else. |
| 10 | waiver `framework.vite.tests` (until 2027-01-31) | No vitest; hand-written `frontend/tests/*_checks.mjs` jsdom suites | debt | Port the suites to vitest. Waiver goes away. |
| 11 | waiver `layout.service-structure` (until 2027-01-31) | `frontend/tests/ledger_checks.mjs` 1160 lines, `states_checks.mjs` 998 lines (limit 800) | debt | Split one file per concept (bead nbmm.199). Waiver goes away. Also note ADR 0043: layout is judged per stack; `src/` is Python-only. |

Also review the `[[edge]]` (`frontend` to `backend/ui/BUILD`) and the consumer-owned hand code that duplicates something blueprint or shelf should own (`backend/tools/guard.py`, `backend/tools/release.py`, `backend/tools/dev.py`, `frontend/scripts/build_stamp.py`, `bundle_check.py`, `demo/build_*.py` fixtures).

## Do

1. In a fresh fda worktree from fetched `origin/main`, read each exception's reason, the code behind it, and `docs/decisions.md` 2026-12-18. For each of the 11 write verdict (1, 2 or 3), evidence (file:line, commands you ran), and the smallest fix.
2. Blueprint defects (verdict 2): shelf bead first (`~/.config/task-loop/bin/tl task create ... --parent shelf-nbmm --labels blueprint-next`, bug beads need "## Steps to Reproduce"), failing test, fix, `just check` bare, PR, release per `docs/runbooks/release-blueprint.md`.
3. Consumer fixes (verdict 1): in fda, PR, `just check` green, bare `blueprint` exit 0 with an empty plan.
4. End state target: zero overrides, zero waivers, or a short list for the owner to rule on with the exact reason blueprint cannot fit.
5. Merge your own PRs after the gate (owner delegated merging). Never `--no-verify`, never force-push, never touch fda's untracked `demo/edge/tmp*` folders.

Report as a table: exception, verdict, what changed, PR links, what is left for the owner.

## Corrections from the gap assessment (read first)

Source: `docs/missions/blueprint-next/gap-assessment-2026-12-21.md` (read it fully before starting).

- 14 exceptions, not 11: add waivers `stack.node.tests`, `stack.node.coverage`, `tools.uv-only` from fda `backend/pyproject.toml`. `tools.uv-only` fires only on a git-ignored folder in the main checkout: delete.
- Run against blueprint 0.45.3, not fda's pinned 0.45.0 (the 0.45.3 engine already plans a re-render and a pin move).
- `gate.clean-clone` override is unscoped, so it also excuses a failing clone. Delete; budget 120 s vs 263 s measured today.
- Rows `layout.service-structure` (3 of 3 consumers) and shell `detection` (3 of 4 repos) are excepted everywhere: blueprint defects (beads .208 and new). Do not just port fda's tests around them without telling the owner.
- fda candidates for deletion or reuse: `backend/tools/guard.py` (302 lines), `frontend/tests/suites.py`, `frontend/mod.just` wrappers, `build_stamp.py`, `bundle_check.py`, shell tests under `backend/tests/*.sh` (rewrite as pytest).
