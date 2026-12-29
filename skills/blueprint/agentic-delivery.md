# Agentic delivery: how agents build, test and gate a repo

Doctrine for a repo where coding agents do most of the work: roles, test layers, what runs when, gate speed, review,
landing. Stack-neutral; builds on [docs/agents/testing.md](../../docs/agents/testing.md).

**An audit.** Each row: a rule, why, a check. Judge every row ✅ / ❌ / untested with one line of evidence (`path:line`, a
command and its output, a number). No "partly"; a row that does not apply says why. Write the result to
`docs/blueprint/agentic-delivery.md` in the audited repo, ❌ rows first, each with its fix; fixes become beads.

## 1. Roles and models

| # | rule | why | check |
|---|---|---|---|
| R1 | Agents assume instead of asking; each assumption is a typed record (task, step, text, reversible y/n). Ask only when the step cannot be undone. Never a timed auto-default. | Unread asks stall tasks for hours | asks in the last 20 tasks: each irreversible |
| R2 | The owner reads assumptions only when a later failure traces back to one; the dashboard shows a count. | Nobody reads 200 assumptions | the failure report links its assumption |
| R3 | A structural change (rewrite, move, new layer) is built by strong agents in worktrees, one release each, never by the unattended loop. | A cheap writer on a structural move makes a second god object | the rewrite's commits come from supervised sessions |
| R4 | The unattended loop gets test-only, tooling and feature tasks on files the rewrite does not touch. Tasks touching rewritten files wait (label `after-rewrite`). | Each line added to a file being rewritten moves twice | open loop tasks vs the rewrite's file list |
| R5 | One agent per worktree, own branch; the main checkout is the owner's. | A commit hook stashes uncommitted edits; a second agent's write there is lost (shelf ADR 0019) | `git worktree list`; no agent edits in the main checkout |
| R6 | Cheapest capable model per role; the most expensive never runs in the loop. Same-family reviewer only when it is the only lane up. | Same-family review shares the writer's blind spots; top-tier models in a loop burn the quota | the routing table; the review log's families |

## 2. Agent context

| # | rule | why | check |
|---|---|---|---|
| C1 | AGENTS.md holds only what an agent cannot work out from the code: where things live (folders, not files), commands, mistakes to avoid. | The rest is re-read every session for nothing | each line: could `ls` or `grep` answer it? → delete |
| C2 | Harness- and model-specific files (`claude.md`, `codex.md`) load on demand only. | Every session pays for every harness's file | the root file links them by trigger |
| C3 | Early development says so: "no backward compatibility, nothing is precious (code, saves, screenshots)". | Else agents spend tokens on shims, migrations, old-save corpora | the line is in AGENTS.md |
| C4 | Prompts send what the agent needs inline (the current stage's diff up to ~24 KB, the spec, check results); paths and stats only on overflow. | File dumps and base context dominate token use | the prompt builder's caps |

## 3. Acceptance and test layers

| # | rule | why | check |
|---|---|---|---|
| T1 | The planner writes acceptance as Gherkin scenarios, as text in the task, not test code. The writer implements each as one test. A BDD runner is optional; a plain test per scenario suffices. | Unmappable acceptance is unverifiable; free-written unit tests pile up without pinning behaviour | each closed task: every scenario maps to one test |
| T2 | Every test has one layer tag: **@domain** (in memory; no files, processes, network), **@contract** (one shared suite against the real adapter and its fake), **@smoke** (one full real run per feature). A framework adds its own (e.g. `@sim` .NET only, `@look` one behaviour in the engine). | Untagged tests drift toward full real runs, the slowest kind | untagged tests = 0 |
| T3 | Domain code does IO only through ports (Git, task store, checks, delegate) and typed stores, each with an in-memory fake in the port's own package. No filesystem-mocking library. | Patching builtins hides where IO happens; a port names it | rule test: no `tempfile` / `subprocess` import under `python/tests/domain/**` |
| T4 | Every fake is pinned by the @contract suite the real adapter also passes. | An unchecked fake drifts | each fake has its contract suite |
| T5 | No free-written unit tests. Unit tests: one function's rule (tables); property tests: maths. Behavioural tests stay; tests pinning internals go. | Test count is not behaviour coverage; pinned internals break on every refactor | sample 20 new tests: each names a behaviour |
| T6 | Coverage floors stay low (line 65, diff 60, no branch floor): a backstop, never a target. | High floors breed thousands of slow tests | the floor values in the gate |

## 4. Test count and cost

Suites are rarely full of redundant behaviours; they are full of redundant cost (shared `setUp`, process starts per test).

| # | rule | why | check |
|---|---|---|---|
| K1 | A test of a pure function calls it directly; never a whole-engine run to observe one value. | A full run per pure-function test | grep full-run helpers in tests whose assertion reads one function's result |
| K2 | One happy-path @smoke per feature; its facets are assertions on that run, not separate runs. | Identical runs repeated per facet | count identical run setups |
| K3 | Expensive fixtures (a repo, a database) built once per process, copied per test. | Copying beats rebuilding | `setUp` spawns no process |
| K4 | Cases of one rule = rows of one table test. | Same coverage, fewer tests | — |
| K5 | Bound cost by processes started, not seconds. | Wall-clock asserts fail on every loaded run | no `assert elapsed <` in tests |

## 5. Test radius: what runs when

| # | rule | why | check |
|---|---|---|---|
| S1 | Dev loop: @domain always (seconds); @contract/@smoke selected by the change. | Full suites per edit make the writer wait minutes per round | the dev command's selection |
| S2 | Selection derives from the import graph (a test module's static import closure ∩ changed modules), never a hand table. Needs a no-lazy-import rule so static closure = runtime closure. | A hand map is a second copy of the graph and drifts | the selector reads the same graph as the layer rule |
| S3 | A change to a non-code input (goldens, fixtures, config, vendored code) runs FULL. @smoke always runs. | No import edge to select by | selector tests per input kind |
| S4 | The release gate ignores the selector, runs everything. A shadow replay of recent landings turns the selector off on its first miss. | Selection errors must not reach main | the release command; the replay log |
| S5 | Build the selector last, after the code has layers; while hub files hold everything, FULL is right. | Flat code selects 100% anyway | — |
| S6 | Fix rounds re-run only what the diff since the last green round reaches; a conflict fix runs conflict markers and build, not every stage's checks. | Re-running everything per fix wastes hours a week | the fix round's check list |

## 6. Speed on the machine

| # | rule | why | check |
|---|---|---|---|
| M1 | Measure the machine's per-operation tax before optimising code: file write+close, first read, process start. | An endpoint scanner can make each 10-100× slower; the suite is O(tests × processes × files) | a recorded benchmark per machine |
| M3 | The agent stays on the host, with its checks. | Agent logins (Keychain) and edits are on the host; checks are the mass churn | the gate command |
| M5 | Shard on measured per-test durations (heaviest first onto the lightest shard, stable by name), refreshed by an explicit record command, not every run. Unknown tests: a per-module estimate. | Count-based shards are unbalanced | the splitter's input |
| M6 | Tests racing real processes or the clock run serially after the shards, each listed with its reason. | Under load they time out | the serial list has a reason per entry |
| M7 | Keep log handles open; append, never open-close per record. | Every close is a scan | grep `open(... "a")` inside loops |

## 7. Determinism

| # | rule | why | check |
|---|---|---|---|
| D1 | No retries, no `sleep` to sync; wait on a condition. Flaky → fix or delete. | A retry hides the bug | grep retries in test helpers |
| D2 | Ids naming runs, dirs or checkpoints are unique beyond the clock's resolution. | A fast rerun reuses the first run's checkpoint and skips work | id generator test: two ids in one tick differ |
| D3 | A gate or check killed by a signal is a fault (retry or block), never "red tests". | Else a needless fix round, the task closed blocked | exit < 0 maps to a fault |
| D4 | Kill only confirmed PIDs (process group, then proof of death); never by name or pattern. The process that starts a worker owns its death. | Pattern kills hit other agents; a lost signal leaves two writers in one tree | grep `pkill`, `killall` |
| D5 | Hermetic tests: own HOME, temp dir, git config; no real network or OS service. | Local config passes here, fails elsewhere | the test base class |

## 8. Review

| # | rule | why | check |
|---|---|---|---|
| V1 | One reviewer, cheapest capable lane first; input: diff + spec + check results, with a tool-call cap and a token cap. | Uncapped review can outlast the writing | the review prompt's inputs and caps |
| V2 | Every finding typed: axis (spec / standards), severity, confidence, category, evidence (`file:line` + a concrete failure scenario: inputs → wrong output). Only severity ≥ high, confidence ≥ likely, with a scenario, blocks; the rest are notes. | Untyped findings send work back on non-defects | the review schema |
| V3 | The spec axis maps every acceptance scenario to its evidence; an unmapped scenario is a finding. | Catches what was never built | the review output lists the map |
| V4 | Mechanical diffs skip review deterministically: only when every changed path is docs, allow-listed config, a 100% rename, formatter-only or generated. | Reviewing a rename costs a full round | the skip rule's path list |
| V5 | A reviewer model earns its place on a replay of labelled send-backs (real defects per M tokens). | Many false positives cost more than a dearer model | the eval result |

## 9. Gate and landing

| # | rule | why | check |
|---|---|---|---|
| G1 | The local gate is the only gate. No repository has CI (ADR 0027). | Remote CI blocks nothing useful and stalls everything | no workflow exists; `gate.no-ci` fails one |
| G2 | One command is the gate; landing holds a lock; the release suite runs on the rebased result before push. | Two loops race to land on one main (test the race with real processes) | the land lock and its test |
| G3 | Agents run the selecting gate (`just check`) per task; the full suite (`check-all`) only before a release tag. | The full suite re-proves what the selected gate and its receipts proved | agents' gate calls in the last 20 task records |
| G4 | A scanner of all history (secrets across every commit and branch) stays out of the gate. | Same history scanned every run | gate steps |
| G5 | Rebase at land, squashed to one commit; after a stop, squash the WIP commits and try a conflict fix before restarting the branch. | A merge gives the same conflicts; restarting loses work | the land path |
| G6 | Classify every run against a failure taxonomy (MAST, arXiv 2503.13657); show the result with the run. | Unclassed failures repeat unnoticed | the run report has the class |

## 10. Running the audit

1. Read the repo's AGENTS.md, gate command, test tree, loop config and the last 20 closed tasks' records.
2. Judge each row in sections 1-9. A number beats a claim: count tests per layer, time the gate, count process starts in one
   @domain test.
3. Write `docs/blueprint/agentic-delivery.md` in the repo: ❌ rows first (rule id, evidence, fix), then untested, then ✅.
4. One bead per ❌ fix. A rule wrong for this repo → a `blueprint lacks:` bead in the shelf with the evidence, never an
   exception granted in chat.
