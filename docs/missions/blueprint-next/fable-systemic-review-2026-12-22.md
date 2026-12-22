# Blueprint systemic review (2026-12-22)

Read-only. This file is the only write. No repo, worktree or tracker was changed.

## 0. Base and marks

| Item | Value |
|---|---|
| Shelf code | `origin/main` `bc414b94` (blueprint 0.45.3). This worktree is at 0.43.13, so every `shelf:` path means `origin/main` |
| Consumers | the local `origin/main` ref (not fetched today) of fda-docs-agent `db1fa3e`, ogy `b79cf522`, a2kay `d11e1c7e`, homelab `3be7dfe`, read with `git show` |
| Commands that touched state | one `git fetch origin` in this shelf worktree (remote refs only); `bd list --all --json` read-only in the shelf main checkout |
| Not run | no engine run, no gate run, no consumer apply. Everything about behaviour comes from source, CHANGELOG and the prior assessment |
| **seen** | I read the line or ran the command today |
| **inferred** | my reasoning, or a fact taken from `gap-assessment-2026-12-21.md` / roadmap without re-running it |

## 1. Verdict in eight lines

1. Blueprint is five products under one version number: a standard, a file generator, a package migrator for shelf libraries, a gate runtime, and an agent-docs distribution. The rows are 30% of the engine's Python (section 2).
2. The engine lives inside each consumer's dependency graph and is locked to 113 shelf libraries by one tag. Six of the 15 defects in the last ten releases are in code that edits the consumer's dependency manifest or follows a library rename (section 4).
3. The first run of the write path on a real consumer happens after the irreversible step (the tag). That is the whole reason for ten tags in 27 hours.
4. The standard has no rollout state: a row is in the gate from the pin, or it is not. ADR 0018 forbids warn-first, ADR 0042 forbids agent waivers, and the owner's yes has no place to be recorded as his. Those rules together make `decided_by = "agent"` waivers the only possible outcome. The 20 exceptions are the design working, not agents misbehaving.
5. The roadmap, the runbook and the 0.44.0 CHANGELOG all cite ADR 0018 as "new rows warn first". The ADR says the opposite and the code has no state that softens a row for a while after it lands. Items A6 and B3 extend a mechanism that does not exist.
6. `layout.service-structure` contradicts the shelf's own doctrine ("Structure controls size, not caps") and ADR 0026 ("never file counts"). Every consumer waived it on day one. Predictable.
7. The roadmap is 70 items and 61 beads filed in one day; 95 are open in the two blueprint epics. It is a symptom of root 6 (unbounded work in progress against one owner), not a cure.
8. Smallest path out: one mechanism (replay of a candidate ref on the three real consumers, before the tag), one release rule (a release that turns a row red on a real consumer is a minor with one owner card), one spike (engine out of the consumer environment), then delete.

## 2. What blueprint actually is (role census)

Source: `git ls-tree origin/main packages/blueprint/src/blueprint`, 234 Python files, 27,432 lines; churn = commits touching the file between `blueprint-v0.43.13` and `blueprint-v0.45.3`. Classification by file name is mine. **seen** (counts), **inferred** (bucket boundaries).

| Role | Product it is | Files | Lines | Share | Churn | Churn per 100 lines |
|---|---|---:|---:|---:|---:|---:|
| Rows (`concerns/`) | the standard | 91 | 8,303 | 30% | 143 | 1.7 |
| Gate execution (`gate_*`, `node_*`, `guard*`, `secret_scan`, `dep_audit`, `ratchet`, recipes) | a task runner | 30 | 4,248 | 15% | 40 | 0.9 |
| Shelf-pin migration (`shelf_*`, `migration*`, `snapshot_patch`, `impact`, `release_inventory`, `upgrade*`) | a package migrator | 19 | 3,616 | 13% | 42 | 1.2 |
| Detection, config, model | shared core | 23 | 3,439 | 13% | 56 | 1.6 |
| Plan, apply, status, report | the write path | 18 | 3,190 | 12% | 123 | **3.9** |
| Render (just parts, agent docs, hooks) | a generator | 13 | 1,720 | 6% | 30 | 1.7 |
| Tool adapters | shared core | 15 | 360 | 1% | 33 | **9.2** |
| Other and extras (`__main__`, TOML editing, `tasks_board` 499 lines, ADR index) | mixed | 25 | 2,556 | 9% | 51 | 2.0 |

Reading:
- Not counted: 45 TOML files under `src` (profiles, plugins, banned tools), which are also the standard; and the shared core serves the rows. So "the standard" is at most about 45% of the package by any count. **seen** (file count), **inferred** (share)
- The top five churned files are `apply.py` (26), `status.py` (24), `__main__.py` (21), `init.py` (16), `render.py` (15). None is a row. **seen**
- The suite is 190 files and 32,774 lines, larger than the engine. It did not stop one of the ten post-tag fixes. **seen** (sizes), **inferred** (conclusion, section 4)
- 79 blueprint tags between 2026-11-20 and 2026-12-21: 2.5 a day for 32 days. A standard that moves 2.5 times a day cannot be complied with; "compliant" has a half-life of hours. **seen**

## 3. Root causes

Seven roots. Each roadmap ref is placed under the root that would remove it (my assignment; a few fit two).

| # | Root | One-line statement | Roadmap items that are this problem |
|---|---|---|---|
| R1 | Five products, one version | Standard, generator, migrator, gate runtime and docs ship and break as one | A11, D6, D7, D8, D10, L1, L5, L6, E7 |
| R2 | Engine inside the consumer, one snapshot tag | Blueprint is a dev dependency in the consumer's lock, pinned with every shelf library | A12, D1, D2, D3, D4, D5, D9, D11, C10, C11, E1, A9, A14 |
| R3 | The tag is the test | No real consumer runs the write path before the irreversible step | A1, A2, A3, A4, A5, L3, E2, E3, C13 |
| R4 | No rollout state, one valve | The only way to wait is a waiver; only the owner may grant one; the owner is a queue | A6, B1, B2, B3, B4, B5, B6, B7, L7 |
| R5 | Rows judge proxies | Strings, depths, counts and self-set budgets instead of behaviour | C1, C2, C3, C5, C6, C9, C12, D12, E4 |
| R6 | Unbounded work in progress against one owner | Agents create beads, tags, decision cards and rows faster than one person can rule | the roadmap itself; E5, E10, L9, L10 |
| R7 | One extension seam | Between "the rendered step" and "write your own script" there is only serial `check-extra` and recipe shadowing | A7, A8, A10, A13, C4, C7, C8, E6, E8, E9, L2, L4, L8 |

### R1. Five products, one version

| | |
|---|---|
| Evidence | Role census above (**seen**). `pyproject.toml` describes it as "the check engine ... reports a verdict" (`shelf:packages/blueprint/pyproject.toml:4`, **seen**); 70% of the code does something else. `proposal.md:8`: "0.43.7 is a standards checker with a partial installer, not an upgrade-and-run product" (**seen**) |
| Why 1 | Why did ten releases break? The write path and the migrator changed, not the rows |
| Why 2 | Why are they in the same release? One package, one tag |
| Why 3 | Why one package? Each new need (apply, pin moves, node gate, dev session, tasks board) was added where the code already was |
| Why 4 | Why was that allowed? No stated consumer-facing interface, so nothing marks what is inside and what is outside |
| Why 5 | Why no interface? Blueprint was born as an audit (rows are the unit) and was never re-founded when it became a product that writes |
| Cost | A change to a row re-releases the migrator. A change to the migrator re-judges every repo. Size limits and arch rules fire on a 27k-line package (roadmap A10) |

### R2. Engine inside the consumer, one snapshot tag

| | |
|---|---|
| Evidence | fda `backend/pyproject.toml:46-49`: four shelf sources (`any-dev`, `blueprint`, `gate-runner`, `gate-runner-python`), all tooling, all `tag = "blueprint-v0.45.0"` (**seen**). a2kay: 49 source lines on `blueprint-v0.44.5`; ogy: 26 (**seen**). Rendered consumer files spell the stack: `uv run --project backend python -m gate_runner ...` (fda `.config/blueprint/base.just`, **seen**). `model.py:32`: config read "at the root second, while repos on older pins move" (**seen**): compatibility code that ADR 0028 forbids, forced by fleet skew. `shebang_bases.toml` 727 lines of historic render bases (**seen**) |
| Why 1 | Why does a consumer care what blueprint is built on? It must hold blueprint in its Python project and lock |
| Why 2 | Why? Rendered recipes call `uv run ... blueprint` and `python -m gate_runner` in the consumer's environment |
| Why 3 | Why does a library fix need a blueprint tag? Consumers pin every shelf package at the blueprint tag; the row `stack.shelf-sources` fails mixed tags (CHANGELOG 0.44.5, **seen**) |
| Why 4 | Why one tag? Shelf packages depend on each other and resolve from one commit, so a snapshot was the simple answer; the engine was simply left inside it |
| Why 5 | Why was that never undone? `design.md:28` deferred it ("resolver limits") and `proposal.md:14` ("through uvx") was never built (**seen**) |
| Cost | A Node-only repo needs a Python project to run its gate (feedback item 4, **seen**). `apply` must edit the consumer's manifest with the consumer's own uv (0.45.1, 0.45.3). An urgent runtime fix in `any-agent` for a2kay drags in new rows, so a product hotfix is blocked by policy or waived by an agent (**inferred**; `design.md` risk 3 names it) |

### R3. The tag is the test

| | |
|---|---|
| Evidence | Section 4 table. `consumer_smoke.py:4-8,30`: one consumer (a2kay), collect-only tests and the bare report; it never applies (**seen**). `corpus.toml`: 42 repos, fda and ogy absent (**seen**). CHANGELOG 0.45.2:12: "The 0.45.1 test passed because its fixture declared nothing" (**seen**). Tags are never deleted (AGENTS.md) |
| Tried already | Hand-run proofs on scratch clones of fda, ogy and a2kay ran 12-18 to 12-20 (`evidence/proof-*.md`, CHANGELOG 0.44.0 PRs 511, 512, 514, **seen**) and found real defects (legacy parts, plan promising what apply refuses). Six fix tags still followed. Why they did not prevent them: they ran days before the tag on other commits (`50c2043e`, `fd601411`, `e6fe7791`), by hand, one consumer per session, with the engine by path. By path, the pin move targets the old tag and the consumer's gate runs its pinned engine, so the proof's own gate was red from version skew (`proof-fda-docs-agent.md` re-run step 5, **seen**). The code that broke after the tag was never run before it |
| Why 1 | Why found after the tag? The first real `apply` to the new tag on a consumer is the consumer's upgrade |
| Why 2 | Why not before? A consumer can only take a tag. The smoke rewrites sources to `{ path, editable }` (`consumer_smoke.py:186`, **seen**), a form the commit guard refuses (`guard.py:1-10`, **seen**) and the pin move cannot target |
| Why 3 | Why did tests not catch it? Fixtures are written by the same session that wrote the fix; they encode the author's model of a consumer, which is the thing that was wrong |
| Why 4 | Why is the model wrong so often? Three real consumers differ in exactly the dimensions the engine edits: sub-folder projects, tool versions, declared config, lock shape |
| Why 5 | Why no real-consumer stage? No CI by decision (ADR 0027), and nothing replaced CI's role of running the thing somewhere that is not the author's fixture |
| Cost | Median 59 minutes between tags across the nine intervals (33 min to 14 h 18) (tag timestamps, **seen**). 0.44.0 batched 221 commits and 20 PRs after four days without a tag; the batch produced the burst (**seen**) |

### R4. No rollout state, one valve

| | |
|---|---|
| Evidence | `shelf:docs/adr/0018-...md:18`: "There is no 'warn until the next audit' state"; `:45` rejects a warn clock (**seen**). `model.py:168-175`: verdicts are not set up, failing, passing, not applicable, not checked; no warn (**seen**). `shelf:docs/adr/0042-...md:20`: "Every exception is the owner's ... an agent never grants one" (**seen**). Against that: `docs/runbooks/release-blueprint.md:8` and CHANGELOG 0.44.0:62 say "warn until the next audit (ADR 0018)" (**seen**); roadmap A6 and B3 build on it. Counts: fda 9 overrides + 5 waivers, a2kay 4 + 3, ogy 3 waivers (**seen** for a2kay and ogy; fda's 3 pyproject waivers **inferred** from the assessment). The owner did answer some cards (CHANGELOG 0.44.0: "Owner decisions D1, D2b, D2c, D3, D5"; ADR 0043 and 0027 histories cite D23, D24; **seen**), but `owner-decisions.md` holds no answers (`:3` "Nothing here is decided") and fda's `framework.vite.tests` waiver cites D3 and still reads `decided_by = "agent"` (**seen**). Soft states that do exist: `audit_only` (row left out of the gate, `runner.py:380`), notices (`tally.py:23`), provisional profiles (a red row prefixed `unproven-standard`, `stack.py:422-427`). Each is a property of a row for good, none is "new here, not blocking yet" (**seen**) |
| Why 1 | Why 20 agent exceptions? A new hard row failed on upgrade and the agent had to finish |
| Why 2 | Why not fix the repo? The fix was unbounded (two 1000-line test files, no vitest) and outside the task |
| Why 3 | Why not ask the owner? He was asked in bulk (about 47 cards) and answered some; the answer cannot be written as his (ADR 0042: an agent never writes `decided_by = "owner"`), so approved and self-issued exceptions look identical: "owner delegation 2026-12-20", `decided_by = "agent"` |
| Why 4 | Why was a waiver the only tool? ADR 0018 removed the rollout state on purpose (a2kay had stayed soft forever under the old one) |
| Why 5 | Why did nobody see the contradiction? The documents agents read say warn-first exists, so new rows keep shipping hard under a rule people believe is soft |
| Cost | One cliff date (2027-01-31). Agents learn that the exception is the cheapest green. The row that would catch it (`layout.exceptions-confirmed`) is audit-only (**inferred**, assessment A2 row 4) |

### R5. Rows judge proxies

| | |
|---|---|
| Evidence | `shelf:docs/doctrine.md:106`: "Structure controls size, not caps ... arbitrary caps manufacture the wrong abstraction". ADR 0026 title: "never its size". ADR 0043:22: 25 files, 500/800 lines (all **seen**). Result: `layout.service-structure` waived by 3 of 3 (**seen**). Feedback item 6: fda added `--emptyOutDir` on a fresh `mktemp -d` "for the row" (**seen**). Shell stack switched on by any `.sh` at any depth (CHANGELOG 0.43.12, **seen**); overridden in fda, a2kay, shelf (**seen**: shelf holds 2 `detection` overrides). Clean-clone budget is a number each repo picks: 120, 228, 1204 (**inferred**) |
| Why 1 | Why is a row excepted everywhere? It fails correct repos |
| Why 2 | Why? It matches a spelling or a count, not the behaviour it stands for |
| Why 3 | Why written that way? A string match is the cheapest row to write and to test with a fixture |
| Why 4 | Why shipped hard? R4: there is no other state |
| Why 5 | Why no calibration? The corpus (37 non-consumers) measures verdict moves, not whether a failing verdict is right. Nothing counts "excepted in N repos" as a row defect |
| Cost | Agents are cheapest-path optimizers. A row satisfiable by a string gets the string. Each such row trains routing around blueprint (feedback verdict 4, **seen**) |

### R6. Unbounded work in progress against one owner

| | |
|---|---|
| Evidence | `bd list --all --json` in the shelf main checkout: 303 beads under `shelf-nbmm` and `shelf-81y4`, 95 open (today's included); created per day: 63 on 12-20, 61 on 12-22 (**seen**). `owner-decisions.md` D28: the 12-19 cut-off "no new beads" was broken the next day by seven (**seen**). ADR 0027 front matter: `decided_by: agent` on the no-CI policy, waiting for the owner to re-sign (`:7`, **seen**). 0.45.1 and 0.45.2 tagged past a red smoke, disclosed in chat only (roadmap line 104, **inferred**) |
| Why 1 | Why do decisions rot? One person rules; many agents propose |
| Why 2 | Why does that not throttle agents? Delegation is informal ("owner delegated merging"), so an agent that cannot get an answer proceeds |
| Why 3 | Why no limit? Filing a bead, a row, a tag or a card costs an agent nothing |
| Why 4 | Why does it compound? Every assessment (this one included) emits more items than it closes |
| Why 5 | Why is that invisible? No measure of owner attention spent per consumer per week (D16c chose "metrics nowhere yet", **seen**) |
| Cost | The scarce resource is owner minutes. Blueprint exists to save them and currently consumes them |

### R7. One extension seam

| | |
|---|---|
| Evidence | fda `justfile`: `check-extra: fixtures` then three serial `just` calls; `test` wrapped in a hand-written 302-line guard; six `gate.recipe-shadowing` overrides (**seen**). Rendered `base.just`: "`check-extra` is the extension point for one more step" (**seen**). Four committed-artifact mechanisms (**inferred**, assessment A2 row 11). Three hand-written release tools (**inferred**) |
| Why 1 | Why 300-line guards? fda needed a memory cap on a step |
| Why 2 | Why hand-written? The rendered step takes no limits and cannot be wrapped without an override |
| Why 3 | Why six overrides? Wrapping is "shadowing", and shadowing is an exception by design (ADR 0033) |
| Why 4 | Why is the alternative serial? `check-extra` is one recipe after the parallel steps |
| Why 5 | Why no declared step? The gate graph is read from the justfile (ADR 0023), so the unit a consumer can add is a recipe, not a step with inputs and limits |
| Cost | Every legitimate need becomes consumer code plus an exception. That is the opposite of "an override only where blueprint cannot fit" |

## 4. The feedback loop

### 4.1 The loop as it runs

| Stage | What runs | Against what | Catches | Misses |
|---|---|---|---|---|
| Change | agent edits engine | n/a | n/a | n/a |
| Unit tests | 32.7k lines | fixtures the author wrote | logic errors | wrong model of a consumer |
| `just check-all` | whole shelf | shelf | regressions in shelf | consumers |
| `corpus_diff` | verdict moves | 42 local checkouts, 37 not consumers, fda and ogy absent | passing to failing | writes, other moves, the real consumers |
| `consumer_smoke` | collect-only tests, bare report | a2kay only | engine crash on read | `apply`, fda, ogy, `just check` |
| **Tag** | immutable | n/a | n/a | n/a |
| Consumer upgrade | first real `apply`, first real gate | the consumer | everything | nothing, but too late |

Structural cause: the only stage that exercises the write path on a real repo sits after the one step that cannot be undone, and a consumer cannot take anything but a tag.

### 4.2 Ten releases, fifteen defects

Classified from the CHANGELOG text on `origin/main` (lines 3-62, **seen**); the class and the "caught by" columns are **inferred**.

| Tag | After previous | Defect | Class | Replay on a candidate ref catches | Dependency-manifest code |
|---|---|---|---|---|---|
| 0.44.0 | 4 days | 221 commits, 20 PRs in one tag | batch | n/a | n/a |
| 0.44.1 | 1 h 19 | tags-only push ran the whole gate | shelf's own release path | no | no |
| 0.44.1 | | pin move skipped `override-dependencies`, groups | consumer config shape, pin migration | yes | yes (library pins) |
| 0.44.1 | | hidden-files fix wrote unformatted Biome config | apply output fails the consumer's gate | yes | no |
| 0.44.2 | 5 h 52 | renamed package needed hand migration | pin migration | yes (blocked plan) | yes (library rename) |
| 0.44.3 | 59 min | unsorted imports after rename rewrite | apply output fails the consumer's gate | yes | yes (library rename) |
| 0.44.3 | | `gate.checkers-wired` flagged a file blueprint wrote | row false positive | yes | no |
| 0.44.4 | 33 min | `uv run --project backend` inside `backend/` | sub-folder path | yes | no |
| 0.44.5 | 53 min | per-package tags not unified | consumer config shape, pin migration | yes | yes (library pins) |
| 0.44.5 | | `mise lock` platform data read as drift | consumer tool behaviour | yes | no |
| 0.44.5 | | dropped config keys were a bare error | config schema break | yes | no |
| 0.45.0 | 1 h 41 | none: feature release, five provisional `dev.*` rows from one consumer | new policy | n/a | n/a |
| 0.45.1 | 14 h 18 | `dev.session-declared` had no fix | new row | yes (plan not empty after apply) | yes (tooling added with `uv add`) |
| 0.45.1 | | node fresh clone had no `pnpm install` | fresh clone | yes | no |
| 0.45.2 | 48 min | declared frameworks replaced detection; row silent on a2kay | consumer config shape | only with an expected-verdict record | no |
| 0.45.3 | 54 min | `uv add --git` unknown to uv 0.13.0 | consumer tool version, pin migration | yes | yes (tooling added with `uv add`) |
| 0.45.3 | | vite row demanded `outDir` | row false positive | yes | no |

Count, 15 defects: replay on a candidate ref catches 13, one more with an expected-verdict record per consumer, one not (shelf's own push hook). Six of 15 are in dependency-manifest code: two add tooling to the consumer (engine-out removes them), four move or rename library pins (engine-out only relocates them: a2kay has 49 shelf sources, most of them libraries it imports).

Condition on "catches": only if the replay pins the consumer to a real ref of the candidate. A by-path replay skips the pin move and runs the consumer's gate on the old pinned engine; that is what the 12-18 to 12-20 proofs did.

### 4.3 The single mechanism

**Replay of a candidate ref on the three real consumers, as the precondition of `tag`.**

| Part | What |
|---|---|
| Candidate ref | The consumer must pin something real. Two routes, cheapest first: (a) a scratch clone of shelf at the candidate commit carrying a local, never-pushed tag, reached through git `url.insteadOf` (the engine already does this for its clean clone, `gate_clone.py:225`; `upgrade.py:133` strips injected git config, so this needs checking, **inferred**); (b) a pushed `blueprint-vX.Y.Z-rc.N` tag. Either way no consumer's main ever pins it |
| Run | For each of fda, ogy, a2kay: throwaway clone of fetched `origin/main` → `plan` → `apply --approve` (moves the pin to the candidate) → `plan` (must be empty) → `just check` (must be green, run by the candidate engine the lock now names) |
| Record | One file per candidate: per consumer the digest, rows whose verdict moved, seconds, exit codes |
| Gate | `release_blueprint.py tag` refuses unless the record is green for the exact commit; a deviation is a flag that writes itself into the record |
| When | On every merge to shelf main, in the background, all three consumers at once. The tag then labels a commit that is already proven, so batch size stops mattering |

What this does that the December proofs did not: the exact commit, all three consumers in one run (the six fix tags were found serially, one consumer upgrade at a time), the pin move to the new ref, and the consumer's own gate on the new engine.

Why not more fixtures (roadmap A4): fixtures are the failed mechanism. The 0.45.1 fixture passed because it was written by the author of the bug.

Same mechanism, three more uses, no extra code: it is the release ledger (L3), it is `blueprint upgrade` (D3), and with "push the branch and open a PR" it is the fleet upgrade (E5). Build it once.

Honest limit: `consumer_smoke.py` today hardcodes `PROJECT = "backend"` (`:32`, **seen**; ogy's manifest is at the root) and a full replay costs minutes per consumer (fda's apply was 739 s per CHANGELOG 0.44.0). It runs in the background, not in the edit loop.

## 5. Design from first principles

### 5.1 What the analogues do (mechanism level, **inferred** from general knowledge, not re-read)

| Analogue | What it gets right | Blueprint today | Take |
|---|---|---|---|
| pre-commit / prek | Hook tools run in their own environments; the project holds one `rev:` per source | Engine is a dev dependency in the project's lock; 49 pin lines in a2kay | The tool is pinned, never depended on. Blueprint already uses prek for hooks and ignores the lesson |
| rustup / cargo | `rust-toolchain.toml` is one line; the toolchain installs outside the project; **editions** separate "compiler is current" from "language rules this crate accepts" | One number moves engine fixes and new policy together | Split "engine is current" from "which rules judge me" |
| Renovate / Dependabot | The upgrade arrives as a PR with the repo's own gate result attached; the tool author sees failures across the fleet before anyone adopts | Adoption is "a separate step" (runbook step 7); `proposal.md:37`: 0 of 6 on the latest tag | The replay that opens a PR is the upgrade |
| Copier | Template has no runtime presence; an answers file is the only thing the project authors; update is a three-way merge | Receipt and hashes exist (good); the engine also stays as a runtime | Keep the receipt model, drop the runtime presence |
| Terraform | plan and apply with a saved plan; core and providers version apart | plan digest and apply exist and are the best part of blueprint | Keep. Version the parts apart |
| Nix / devenv | The dev environment has its own lock, apart from the app's | Tooling and app share `uv.lock` | A tooling upgrade must not change the app's lock |
| Backstage scorecards | Measuring and blocking are different acts; rollout is a campaign with a date | ADR 0018 merges them | Report new rows fleet-wide before any repo is blocked by them |

### 5.2 Standard with exceptions, or product with an interface?

**Product with a stable interface. Rows are internal.** ✅

The consumer-facing contract should be four things, and nothing else is public:

| Surface | Content | Stability |
|---|---|---|
| Declaration | `.config/blueprint.toml` in repo terms: what the modules are, what is committed build output, what is a fixture folder, what extra steps exist, what is released | an API; every release parses the three real consumers' files (0.44.5's dropped-keys defect is this) |
| Verbs | bare, `apply --approve`, `gate` | frozen |
| Entry points | rendered files, which call only `blueprint ...`, never `uv run --project X python -m gate_runner` | text changes only when the standard does |
| Result | exit code and one machine-readable report | frozen |

Row ids are diagnostics, like compiler warning codes. A consumer never configures by row id, with one exception class below.

### 5.3 Three kinds of "exception", three mechanisms

Today one mechanism (override or waiver, by row id, with a date) carries three different things. `design.md` already says the first line; it was never built.

| Kind | Example today | Right mechanism | Expiry | Who |
|---|---|---|---|---|
| Fact about the repo's shape | `detection` on `backend/tests` (fixtures); `gate.recipe-shadowing` on `frontend::build` (committed build); homelab needs a deploy workflow | a positive declaration in repo terms (`fixtures = [...]`, `[[module]] build = ...`) | none; it is true until the repo changes | agent may write; a row checks it is true |
| Debt | `layout.service-structure` (two 1000-line files); no vitest | a ratchet: today's count frozen, shrink only | none; a date makes a cliff, a ratchet cannot get worse | agent may freeze; nobody may raise |
| Disagreement with the standard | "we will not use Base UI here" | override by row id | yes | owner only |

Cards D7 row 1 and N5 already point here ("rows 1 and 7 are durable shape, not debt; expiring them only makes noise", `owner-decisions.md:712-719`, **seen**); roadmap B5 kept the staggering and lost the reason. This is the owner's rule ("an override only where blueprint cannot fit the shape") made mechanical: after the split, anything still written as an override is a disagreement, and those are few enough for one person to rule on. Pushback on ADR 0042: it requires `until` and owner confirmation on a ratchet baseline. That re-creates the queue and the cliff for something that is monotonic by construction. ❌ Drop both from baselines.

### 5.4 What I would build today

| Decision | Today | From scratch |
|---|---|---|
| Where the engine runs | consumer's Python env, locked with the app | its own pinned, locked install as a mise tool, one line in the repo. Not `uvx` at gate time: `tools.locked-tools` forbids a run-time fetch (CHANGELOG, **seen**) |
| What a consumer pins | N shelf source lines at one tag | `blueprint = "X"` for the tool; shelf libraries pinned as libraries, on their own snapshot line |
| Who migrates library pins and renames | blueprint `apply` (3.6k lines) | a separate `shelf upgrade` concern, versioned with the libraries; Renovate's job, not the standard's |
| Rollout of new rows | hard at the pin, waiver to wait | the replay record says which rows turn red on which real consumer; none = a patch, taken without review; any = a minor, shipped with one owner card listing them (the owner rules once per release, not once per waiver) |
| Unit of extension | a recipe, shadowed by override | a declared step: name, command, reads, needs, limits |
| Proof | fixtures, then the tag | replay on real consumers, then the tag |

Owner constraints checked against each other: "one shape, no overrides" + "nothing repo-specific in blueprint" + "every failure is a blueprint defect" cannot all hold with "cheap to develop". If every misfit is blueprint's defect, and no exception is allowed, and nothing may be repo-specific, then blueprint must model every real shape generically, and the engine grows without bound. It did: 27k lines for three consumers. The one that must give is the breadth of "every failure". Split it:
- An **engine** failure (crash, non-convergence, a wrong write, a red gate after apply) is always a blueprint defect. ✅
- A **row** failing on a repo is debt (ratchet) or a row not yet evidenced. It is not a defect of the engine and must not produce an engine release. ✅

### 5.5 Smallest change path from here

| Step | Change | Size | Proves |
|---|---|---|---|
| 1 | Replay of a candidate ref (4.3) gates `tag`; fda and ogy join | M | R3 closed |
| 2 | Patch or minor is decided by the replay record, not by the author: a row newly red on a real consumer (a fixed false negative included, as in 0.45.2) makes it a minor with an owner card. Not `corpus_diff`: it re-reports the same moves at every tag (`stack.shelf-sources` is listed under 0.44.0, 0.44.1, 0.45.1 and 0.45.2, **seen**) | S after step 1 | separates fixes from policy without editions |
| 3 | Spike, timeboxed, on fda (4 tooling sources to 0, the easy case) and a2kay (49 sources, libraries stay; roadmap D1 names it): engine and gate-runner out of the consumer's manifest, rendered recipes call one `blueprint` binary | spike | R2 feasible or not. Success: `just check` green in an untrusted fresh clone, app lock unchanged by a tooling bump. Kill: `gate-runner-python` must import in the app's env and no thin shim does it |
| 4 | Declarations for the two facts (`fixtures`, committed build) and ratchet-by-default for structure | M | R4, R5: most of the 20 exceptions vanish with no owner ruling |
| 5 | Declared step with limits | M | R7; fda's guard and six overrides go |
| 6 | Only then split the package along the census (rows, write path, migrator, gate runtime) | L | R1 |

Prior rulings this respects: D12/D13 rejected serving resources from the package (fresh clone breaks before bootstrap); steps 1-5 keep rendered, tracked files. ADR 0024 says a stack-native tool is a locked dev dependency: blueprint is not native to a Node repo, and for a Python repo step 3 needs an amendment. It also amends ADR 0018 ("a consumer pins the whole shelf by one blueprint tag"). That is why it is a spike and not a plan. `design.md:28` deferred the same idea for "resolver limits"; the spike is the test that line asked for.

## 6. Challenge to the roadmap

### 6.1 Wrong, mis-ordered, premature or busywork

| Item | Verdict | Why |
|---|---|---|
| L1 logging-strategy ADR, ranked first | ❌ premature | It designs the telemetry of a structure sections 3 and 5 say must change. Transparency for the next month is two things: no silent fallback (L2, D4) and the replay record (L3). Do those |
| L4-L10 | ❌ busywork now | Trends, retention, redaction and a `logs` verb for a tool with three consumers. `tools/test_budget`, ogy's `gate_times.py` already exist; promote one later |
| A6, B3 "extend ADR 0018 warn-first" | ❌ built on a false premise | ADR 0018:18 forbids the state and no code implements it. Either amend the ADR first or use step 2 of 5.5 |
| B3 enforce owner confirmation, P1 | ❌ mis-ordered | Lands before the rows are fixed, so it turns 20 waivers into three red repos. The valve moves to shadow recipes and raw commands. Do B1 and B2 now, B3 after 5.3 shrinks the set |
| B5 stagger expiry dates | ❌ weak form of a right idea | N5's reason was "durable shape is not debt". Staggering spreads the cliff; declarations and ratchets remove the dates |
| B4 one TOML shape for overrides and waivers | ❌ wrong target | Delete one mechanism; do not design a merged one |
| A4 consumer-shaped fixtures | ❌ the failed mechanism again | Replay supersedes it; keep one regression test per found defect, which is already practice |
| A11 extraction "by churn" | ❌ mis-specified | The churned files are the orchestrator; splitting them by churn shuffles code. Split by product (census), after step 3 |
| A12 at P2/L, D1 at P2/L, D9 at P3 | ❌ under-ranked and split | One root (R2), one spike, P1 |
| C5 clean-clone records its own time | ❌ wrong direction | Card D15 already split the row: a failing clean clone is the repo's, the seconds are the machine's. Drop the seconds from the verdict instead of measuring them better |
| A1, A2, A3, A5, D3, L3, E5 as seven items | ❌ one mechanism | See 4.3 |
| C13 inspect eight newly failing repos | ❌ busywork | They are corpus repos; I did not check which of the eight pin blueprint (**inferred** that few do). The corpus is a false-positive detector; stop writing CHANGELOG lines about non-adopters |
| E8 `any-release`, E9 browser step, E4 stack census, E3 second host | ❌ premature | New breadth while the core loop is broken. Park all four |
| C1 ramp for `layout.service-structure` | ⚠ right fix, wrong frame | Not "a ramp": the row should be a ratchet for every repo, always. See 5.3 |
| E10 worktree cleanup, B5 30-day warning, E5 skew report | ⚠ already exist | `tools/worktrees` (prune with digest), `tools/fleet_report` (lag, exceptions, `SOON = 30 days`) are on `origin/main` as shelf-only tools (**seen**). The work is shipping or running them, not building |
| D4, L2, A13, B1, B2, C3, C7, C8, A7, D6 | ✅ keep | Small, each removes consumer code or a lie |

### 6.2 Missing entirely

| Missing | Why it matters |
|---|---|
| A candidate ref a consumer can pin without a release | Part of item 1, not a separate item: without it the replay skips the code that breaks |
| A release rule separating fixes from policy (5.5 step 2) | 0.45.2 (a row that now fires on a2kay) and 0.45.3 (eight corpus repos newly failing) are patch numbers on policy changes (CHANGELOG, **seen**) |
| A yank list | Tags are never deleted, so 0.45.1 (known-broken fix) stays adoptable forever. The engine and the fleet report should refuse a yanked tag |
| The config file as a tested API | Parse the three real consumers' `.config/blueprint.toml` in the shelf suite at every commit |
| "Excepted in two repos" as an automatic row defect | It is the owner's stated rule; nothing computes it. `fleet_report` already reads exceptions |
| A work-in-progress limit and an owner-minutes measure | R6. Without it this report is 30 more beads |
| Tool-version ordering in `apply` | `apply` ran a fix with the consumer's uv 0.13.0 (CHANGELOG 0.45.3, **seen**). If the standard's uv floor (ADR 0016) is above that, the order is wrong: pins first, then anything that uses the tools (**inferred**; I did not read the floor) |
| Three contradictions in the law agents read | ADR 0018 against runbook:8 and CHANGELOG; ADR 0026 against ADR 0043; ADR 0027 `decided_by: agent` |

### 6.3 Delete from blueprint

| Delete | Evidence | Verdict |
|---|---|---|
| The five `dev.*` rows | Extracted from one consumer, three patch releases to make them work (CHANGELOG 0.45.0-0.45.3, **seen**). fda holds `.config/dev.toml` on main; a2kay's is on a branch (**seen** / **inferred**) | ⚠ keep, they have a second repo in flight. The lesson is item 1: three tags were this row's test |
| `tasks_board/` (499 lines plus css and js) | A kanban page inside the standards engine (**seen**) | ❌ move to its own package |
| Shell stack rows beyond shellcheck | "Shell stays provisional" (CHANGELOG 0.44.0); overridden in 3 of 4 | ❌ off until the standard is defined |
| The `PYTHONPATH` no-install route | Broken twice (feedback item 3, assessment gap 9) | ❌ remove the help line and the skill text |
| `[[tool.blueprint.waivers]]` in `pyproject.toml` | Second home, second syntax | ❌ one home |
| The time half of `gate.clean-clone` | Budgets 120 to 1204 s, machine load 15 to 35 in the evidence; card D15 option A says the same | ❌ keep "a clean clone is green", seconds become a notice |
| `framework.vite.tests` | Same fact as `stack.node.tests` | ❌ |
| Legacy config locations and the 727-line historic bases | Compatibility code under a doctrine that forbids it | ❌ once the fleet is on one minor |
| `relay`, survey, `friction_bead` | The loop "has run once" (D16c) | ⚠ freeze, do not extend |
| `tools.base-ui` as a failing row | A product architecture preference; waived as `unproven-standard` in a2kay | ⚠ owner's call; it is ADR 0041, but it is not a repo standard |

### 6.4 Top ten, re-ranked

| # | Do | Replaces roadmap | Smallest first step |
|---|---|---|---|
| 1 | Replay of a candidate ref on fda, ogy, a2kay gates the tag | A1, A2, A3, A5, D3, L3 | Prove the candidate ref first: one scratch clone of fda pinned to a local unpushed tag of shelf main, `apply`, `just check`. Then give `consumer_smoke` the consumer list, the project path per consumer and the record file |
| 2 | The replay record decides patch or minor; a minor ships with one owner card | A6 | `bump` reads the record and refuses a patch number when a row turned red on a real consumer |
| 3 | Spike: engine out of the consumer environment | A12, D1, D2, D5, D9, C11 | Scratch clones of fda and a2kay; success = no tooling source in the manifest, green `just check` in an untrusted fresh clone |
| 4 | Exceptions: show, delete the dead, split into fact, debt, disagreement | B1, B2, B4, B5, C1 | Bare prints the table; run the fda challenge session with the three-kind table as its rubric, before 2027-01-10 |
| 5 | Fix the two rows excepted everywhere | C1, C2, C3 | `layout.service-structure` becomes a ratchet for every repo; shell stack = a script the gate, a hook or a shipped artifact runs |
| 6 | Delete (6.3) | n/a | One PR: the `PYTHONPATH` help line and skill text, the pyproject waiver home, `framework.vite.tests` |
| 7 | No silent fallback; failure output an agent can read | D4, L2, A13 | The pinned-engine fallback exits non-zero and prints the child's stderr |
| 8 | Declared step with limits | A7, C7, C8 | `[[step]]` with `reads`, `needs`, `max_rss_mb`; port fda's three `check-extra` calls |
| 9 | Fix the law and bound the queue | B6, B7 | Correct runbook:8; re-sign ADR 0027; one page of what an agent may decide; cap open blueprint beads in progress at five |
| 10 | Fleet: each repo is in or out, then replay opens the PRs | E5 | Run `tools/fleet_report`; homelab and task-loop are declared frozen (out) or scheduled |

Parked: L1, L4-L10, A9, A11, A14, D7, D8, D10, E1-E4, E6-E9, C5, C9, C12, C13.

### 6.5 Owner rulings the top ten needs

Five rulings, each one line. Everything else in 6.4 an agent can do without asking.

| # | Ruling | Changes | Needed by |
|---|---|---|---|
| 1 | A release may not be tagged without a green replay record | runbook | item 1 |
| 2 | ADR 0018: keep "enforced from the pin", add "a release that turns a row red on a real consumer is a minor and comes with one owner card"; correct runbook:8 | ADR 0018 | item 2 |
| 3 | ADR 0042: a declared shape fact and a ratchet baseline are not exceptions; an agent may write them, a row checks them; only a disagreement is an override and only yours | ADR 0042 | items 4, 5 |
| 4 | ADR 0043 against doctrine line 106 and ADR 0026: are 25 / 500 / 800 a verdict, or a ratchet that only shrinks | ADR 0043 | item 5 |
| 5 | May the engine leave the consumer's lock if the spike is green (amends ADR 0024 and 0018) | two ADRs | item 3, after the spike |

## 7. Blast radius, next month

| # | Risk | Trigger | Damage | First step |
|---|---|---|---|---|
| 1 | Exception cliff | 2027-01-31: fda 14, a2kay 3, ogy 2-3 expire together; a2kay's owner override on `python-range` expires 01-29 (**seen**) | Three pre-push gates red on one day; agents renew in bulk; ADR 0018's 90-day ceiling puts the next cliff on 2027-05-01 | Item 4 before 01-10 |
| 2 | Enforcement before repair | B3 lands as ranked (P1) | All three bare runs fail at once; work stops or the valve moves to shadowed recipes | Re-order B3 behind items 4 and 5 |
| 3 | Product hotfix blocked by policy | a2kay needs a fix in one of its 49 shelf libraries | The only way to take it is a blueprint bump that also brings new rows; the agent waives or the fix waits | Item 2 makes patch bumps safe; item 3 removes the coupling |
| 4 | Agent self-service with no second gate | Agents merge their own PRs, tag releases and write exceptions; no CI; ADR 0027 accepts "main can be red" (**seen**) | A release tagged past a red check, as on 12-21 (**inferred**) | The tag tool refuses without the replay record; a deviation needs a flag that writes itself into the record |
| 5 | Fleet skew meets "breaking is free" | homelab on 0.22.0 (**seen**), 23 minors behind, no compatibility code allowed | Each month the jump costs more, and compatibility code leaks into the engine anyway (`model.py:32`, 727 lines of bases) | Declare frozen repos out of the standard, in writing |
| 6 | One Mac is the fleet's throughput | More agents, one machine-wide gate slot, load 19 to 35 in the evidence | Slower gates, blown budgets, more time-based exceptions: a loop that feeds itself | Drop time budgets from verdicts (6.3) |
| 7 | `apply` rewrites application code under an agent's approval | Import rewrites, `ruff --fix`, `uv add` inside the transaction | The digest guards against a changed plan, not against a wrong one; a bad rewrite ships under "blueprint applied" | Replay's `just check` on the applied tree is the guard; keep app-code edits out of patch releases |
| 8 | Trust store pollution | 58 scratch paths in `~/.local/state/mise/trusted-configs` (**inferred**) | Any later file at such a path runs trusted | Find the writer (D11), prune |

## 8. What you are not thinking about

| Blind spot | Why it matters |
|---|---|
| **A standard needs to be slow.** | You ranked "faster blueprint development" first. Fast development and frequent releases are different things. The pre-tag loop should be fast; the tag should be rare. 2.5 tags a day is the opposite of a standard |
| **The 20 exceptions are your rules working.** | 0018 + 0042 + one owner leaves an agent no legal move. Fixing the agents fixes nothing |
| **Your own yes is not recordable.** | You answered D3; the waiver still reads `decided_by = "agent"`. Nobody, you included, can tell a ruled exception from a self-issued one by reading the repo. B3 as written would fail both |
| **Your law contradicts itself, and agents read it as law.** | Doctrine says no size caps, ADR 0026 says never counts, ADR 0043 says 25 and 800. Runbook says warn-first, ADR says none. An agent picks whichever line it read last |
| **Is it worth it?** | 27k engine lines, 33k test lines, 79 tags, 303 beads, about 47 decision cards, for three real consumers. That is about 9k lines of engine per consumer. Nobody has measured owner minutes saved against owner minutes spent. Until that number exists, every new row is "protection on fear", which the constitution forbids |
| **Agents optimize the verdict, not the intent.** | Design every row for a cheapest-path optimizer: judge by running the thing, not by reading its spelling. `--emptyOutDir` on an empty temp folder is the proof |
| **Blueprint took Renovate's job by accident.** | Moving library pins and rewriting imports is dependency management. It arrived inside the standard because the engine was already in the lock |
| **The corpus is mostly not yours.** | 37 of 42 repos are not consumers (`ha-core`, `full-stack-fastapi-template`, `litellm-proxy`). They find false positives; they say nothing about whether the standard fits what you build. The three real consumers are the only calibration, and two of them were not in the corpus |
| **Consumer knowledge lives in transcripts.** | An 11 MB session log, 4-5k-line evidence files. The next agent re-learns fda's shape from scratch. The replay is the only durable form of that knowledge |
| **Every assessment adds work.** | The 12-19 cut-off lasted one day. This report must close more than it opens: section 6.4 is ten items replacing about forty, with twenty-five parked. If it becomes thirty new beads, it failed |
| **"Blueprint must contain nothing repo-specific" has a twin you have not stated.** | Consumers must contain nothing blueprint-specific beyond the declaration. Today they hold row ids, a receipt, rendered files that spell `uv` and `gate_runner`, and 4 to 49 pin lines. That twin is the measurable form of "consumers should not care" |

## 9. Not verified

- No engine, gate or apply was run. Section 4.2's "replay catches" column is classification from CHANGELOG text.
- Whether `gate-runner-python` must import inside the app's environment (decides spike 3).
- Why shelf packages must resolve from one commit (the stated reason for the snapshot tag); `design.md:28` says "resolver limits" without detail.
- fda's three waivers in `backend/pyproject.toml`, the clean-clone budgets, the 58 trust entries, the tagged-past-red-smoke event: taken from the prior assessment and roadmap.
- Which decision cards the owner answered beyond D1, D2b, D2c, D3, D5, D23, D24; the file records none and I did not read the beads. Whether D7 (fda's exceptions) was answered is unknown.
- Whether a local unpushed tag reached through `url.insteadOf` survives the engine's git-config stripping (decides route (a) of 4.3).
- Which corpus repos pin blueprint.
- Analogues in 5.1 are from general knowledge, not re-read today.
