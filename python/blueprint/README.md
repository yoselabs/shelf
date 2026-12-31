# blueprint

**Stop judging a repository's setup by reading it.** The check engine behind the shelf's
`/blueprint` skill: it detects what the repo is, runs every checkpoint that applies, in one
process, and reports per checkpoint whether it is set up, whether it works, the evidence, and
the remediation with who applies it (auto, agent, owner). Stdlib only.

## Run it

A stale shelf pin shows in the Plan of bare `blueprint` (`shelf pins to <tag> (migration <digest>)`).
Review that plan, then run `blueprint apply --approve DIGEST` using the digest from a full run, bare or `--audit`,
without `--concern`. Audit digests have an `audit-` prefix; apply recomputes the audit plan only for those digests.
A plain digest recomputes only the bare plan. Apply refuses a changed digest or uncommitted edits to owned files it must change.
It has no `--no-git-check` or `--json` option. Bare `blueprint --json` prints the status value, including `state`, `writes`, `drift`,
`digest`, `next`, and checkpoint `rows`; `blueprint classify --json` prints the ownership receipt.
Apply prints text, stage timings, and a closing result; after writes it judges the repo again, so remaining findings can
keep its exit code nonzero. An unchanged empty plan writes nothing.

Writes never truncate a file to empty; a kill mid-write can leave one file partly new. Restore affected files from the
reviewed committed state, then rerun bare `blueprint` to see the remaining plan. In-process upgrade failures roll back;
a failed restoration names the files left in an unknown state.
Approved upgrades lock and sync each affected workspace/project once, then render.
Only uv workspaces and ancestor uv locks determine lock ownership. Child processes use an environment allowlist and a
300-second timeout; errors retain a bounded stderr tail. Timeout kills uv only; child build processes may survive.
Workspace membership overrides leftover lockfiles. XDG and supported uv/auth environment settings pass through; relocating
Git configuration and UV_PROJECT_ENVIRONMENT are ignored, so sync uses the project's default environment.
Lock/sync/render failures restore files in reverse write order; synced environments are not restored. Forecast is explicitly
unavailable: unexpected non-shelf lock changes are not checked yet and need a follow-up task.
Rollback preserves original file modes and removes new empty render directories. Symlinked AGENTS.md is refused before render writes.
Render targets are captured after the manifest patch and before further writes; identical files are skipped during rollback.

Release recipes (`check-all`) are opt-in: set `[tool.blueprint.gate] release-gate = true` in `pyproject.toml`, then re-render.

`blueprint --audit` compares tracked Dockerfile and Compose digest pins with the same registry tag over HTTPS, without
Docker or credentials. Behind pins appear with individual approval IDs. After the owner's yes, run
`blueprint image-update --approve ID --said "<owner words>"` (repeat `--approve` for more pins; `--repo` selects a repo).
Only those references change; file edits or a changed registry digest invalidate approval. Whole-image ARG defaults used
once can be updated; shared/composed declarations are reported for review. Private or unreachable registries are
informational and leave affected pins unchanged. Own `${IMAGE_TAG}` images are skipped. Newer version tags are not checked
or applied. This report runs only in the audit, with no schedule or bot.

`blueprint gate render` hashes each `.config/blueprint/**/*.just` body and `step-inputs.toml` in a leading `#` comment.
Unedited parts update and stale unedited parts are removed. An edited part is kept byte for byte and reported;
render and apply refuse conflicting edits before writing the rendered parts.
Legacy parts without a hash are adopted silently only when their bytes equal the current rendered body (including an
old-folder part's new-folder render), or one of the six exact tracked shebang base renders recorded with producing commits
in `src/blueprint/shebang_bases.toml`. Those six historic bases are the shelf's own renders (with shelf-only gate steps);
no consumer base matches them. A consumer on a pin older than `14581e0c` exits 2 once on `base.just` and must reconcile it.
All other headerless parts whose render changed exit 2 on the first upgrade and must
be reconciled once: inspect `git diff` first if unsure, move custom recipes to the repo's own justfile, delete the part,
then rerun `blueprint gate render`. Stale headerless parts also require reconciliation unless their new-folder twin matches.
CRLF/autocrlf checkouts count as edited: hashing and legacy adoption compare exact bytes, without newline normalization.
`blueprint gate render --check` reports these reconciliation needs. If apply plans a manifest change that changes or removes
a legacy body, run render first to adopt matching legacy parts before generating a fresh plan. Case-variant names such as `Base.just` conflict
with `base.just` and must be reconciled before any writes; they are never deleted after writing the canonical destination.
Two module folders with names differing only by case (for example `apps/UI` and `libs/ui`) produce colliding rendered
destinations. Rename a module folder and update its `[[module]]` path before rendering; deleting the part cannot resolve that collision.
`render --check` uses the same refusal preflight as render: exit 2 means reconcile or fix access first; exit 1 means renderable drift.

Bare `blueprint` is read-only: it prints State (new/current/stale), Detected, the Plan with a DIGEST, Not run and Next. `blueprint apply --approve DIGEST` writes the plan that digest names (it stops if the plan changed or an owned file has uncommitted changes); a failing row's install fix shows as a diff in the Plan and the same `apply` runs it; `blueprint gate <step>` runs one step of `just check` (the justfile and hooks call those). Beads and git hooks are settings in `.config/blueprint.toml`: `[settings] beads = true`, `no-hooks = true`. A repo that does not pin it yet runs it from a shelf clone beside it:

```bash
uv run --project ../shelf/python/blueprint blueprint --repo .
```

`.config/hidden-files/allow.toml` records reasons and the owner's dated yes for hidden code. Declared generated outputs,
declared node builds with a rendered build-check, and exact tool config files such as `components.json` need no entry.
After a successful hidden-file scan, `blueprint apply` deletes entries covering only proved outputs, naming one exact existing
non-code file, or no longer hiding anything, preserving comments and other entries. Stale entries keep failing until deleted.
Folder and glob entries covering other paths still need their reason and the owner's yes.

Use `blueprint exception` to record exceptions; nobody types an exception record. Every verb accepts `--repo <path>`:

```bash
blueprint exception list
blueprint exception add override gate.hooks-recipe --reason "hooks are installed by hand" --adr 0003
blueprint exception add waiver gate.hooks-recipe --reason "waiting for upstream" --until 2027-01-15
blueprint exception add allow 'vendor/*' --reason "vendored source" --until 2027-01-15
blueprint exception add approval noqa:S608 --file src/app/query.py --count 1 --reason "constant table name"
blueprint exception add approval 'setting:importlinter.ignore-imports=app.a -> app.b' --file pyproject.toml --contract siblings --reason "temporary cycle"
blueprint exception yes <id> --said "<the owner's actual words>"
blueprint exception no <id>
```

`add` records an agent's pending request and prints its stable id and the question to ask. Ask the owner in chat,
one question per exception; record only what they actually said. `yes` accepts several ids, records today's date,
quotes the answer in `said`, and binds it to the claim's count and expiry. `no` removes records.
Comments, ordering and newlines outside the edited fields stay intact; existing records are edited in their current file.
Waivers retain the 90-day limit from `since` (defaults to today). Overrides require `--expires` or `--adr`.
A new or widened claim needs a non-empty quote; a stale quote cannot cover a wider count or expiry.
Records already on the default branch without a quote remain valid. The quote is an agent's assertion of what happened
in chat, not authentication: an agent can still fabricate the words or the confirmation binding.

In a clone whose mise config is untrusted, `uv` and `python3` are mise shims that refuse with raw errors before blueprint starts; run the command through the skill's launcher, `sh <shelf>/skills/blueprint/trust-first <command>`, which prints the one-line diagnosis (`mise trust --yes <config>`, exit 3) first and never trusts for you.

| flag | effect |
|---|---|
| `--list [PREFIX]` | list the checkpoints instead (id, statement, the fact that turns each on), with `--json` as JSON |
| `--json` | the run as JSON, for agents and evals |
| `--write` | `.config/blueprint/reports/README.md` (one row per concern, grouped by layer) and `<concern>.md`, one table per concern: a git-ignored folder; the audit writes nothing tracked (ADR 0018) |
| `--audit` | also the audit-only checkpoints: slow ones (a fresh clone running `just check`) and ones that read this machine's bd database, which a bare clone does not have |
| `--concern X` | one registered concern only (for example `stack`); unknown names, including report labels such as `stack/python-uv`, are refused with the valid names |

Exit codes: `0` everything passes or does not apply · `1` something fails or is not set up ·
`2` nothing fails but something could not be checked — never a pass.

Processes default to a 120-second timeout. Set `BLUEPRINT_TIMEOUT` to a number of seconds (a float) to raise the timeout on loaded machines. Each call uses the greater of its own timeout and this environment value; the variable never lowers a call's timeout. Git timeouts are reported with the command and elapsed timeout.

## Image delivery

Record the owner's approval with a command; no TOML or YAML editing:

```bash
blueprint image yes --image ghcr.io/owner/app --dockerfile backend/Dockerfile --compose deploy/compose.yml --said "<the owner's actual yes>"
```

The command pins actionlint 1.7.12 through mise when absent and locks it, preserving existing pins. Run `just tools` to
install the added tool. Repeat the command with a new quoted approval to change paths or enable homelab deployment later.

Provide a publishable Compose file (no `build:` or bind-mounted files) and `smoke.sh` beside the Dockerfile: one image reference argument,
start it once, exit 0 on success, clean up containers on exit. `blueprint docker init` can write missing Dockerfile, ignore
and smoke starter files; the project owns them afterward. Blueprint manages the workflow and `just image-test`.
Context comes from a Compose build naming this Dockerfile, then the recorded image context, then its source paths;
legacy `deploy/` defaults to the root. `--context <path>` names another context. `just image-test` builds locally and runs the same smoke script;
it is never part of `just check`.

The workflow runs after pushes to main, builds amd64 with a registry cache and SBOM, then smoke-tests and scans before
publishing `sha-<full-commit>` and the Compose package under the same tag. Already published tags skip rebuilding. Only
the current main head moves the `main` image tag. Actions use commit SHAs; Grype uses an exact release and checksum.
`gate.no-ci` accepts only the exact managed workflow. Upgrading without opting in preserves existing workflows; adoption
refuses an authored or edited `image.yml`. Reconcile custom build arguments and smoke behavior before removing the old
workflow and adopting; Blueprint does not migrate them automatically.

Add `--homelab-stack <name> --homelab-said "<the owner's actual yes>"` to opt into the homelab deployment job. Provision
`HOMELAB_DEPLOY_APP_ID` and `HOMELAB_DEPLOY_APP_KEY` as in `iorlas/homelab/docs/runbooks/onboard-app-repo.md`; the job
dispatches, waits, and prints the failure log. The Compose package must be readable by that deployment.

To request a temporary scan exception:

```bash
blueprint exception add override image.vulnerability --scope CVE-2026-1234 --reason "<why>" --expires 2027-01-15
blueprint exception yes <id> --said "<the owner's actual yes>"
blueprint gate render
```

Only confirmed, unchanged approvals with an end date are rendered into the scan configuration. The scan checks dates
at runtime; expired exceptions stop excusing findings even when the workflow has not been re-rendered.

## The tasks board

The one beads UI blueprint gives every repo that has a `.beads` folder: a live local page (tree, board, filters) served by `python -m blueprint.tasks_board`. `just tasks` starts it and opens the browser, `just tasks-stop` stops it. The board binds its own port on 127.0.0.1: one stable per worktree path (21000-28999), the next free one when taken; the url is printed and kept in `.cache/tasks-board.url`. Needs `bd` on PATH; a worktree reaches the main database through BEADS_DIR.

## The dev session

A repo that declares `.config/dev.toml` (the `any-dev` package: one session per worktree, services on ports it holds) gets the `dev` recipe in `.config/blueprint/dev.just` and a line in the AGENTS block; `just dev` starts the session and prints the urls, `just dev stop` ends it. Blueprint only renders and judges, it never starts a server. The `dev.*` rows (provisional) judge the surfaces around the spec: `dev.session-declared`, `dev.no-fixed-port`, `dev.proxy-from-env`, `dev.loopback-only`, `dev.state-ignored`.

## Verdicts

`agents.instructions`: keep instructions in `AGENTS.md` as the single source. An optional regular `CLAUDE.md`
may contain only the single line `@AGENTS.md`, followed by a newline or blank lines. Copies, symlinks, extra text
and an import without `AGENTS.md` fail; a repo with `AGENTS.md` and no `CLAUDE.md` still passes.

`not set up` · `failing` · `passing` · `not applicable` · `not checked`, from two answers per
checkpoint: *set up?* and *working?* A check that crashes, or passes with no evidence, is
`not checked`.

`stack.tool-pins` and `stack.mise-no-ranges` accept exact Python distribution versions for `pipx:` and `uv:` tools,
with any number of release components (`2`, `2.15`, `2.15.0`, `1.2.3.4`) and exact PEP 440 pre/post/dev/local suffixes.
Keep the published spelling: `"pipx:import-linter" = "2.15"` needs no invented `.0`. Both checks reject Python ranges,
wildcards and `latest`; npm and other tools keep the existing three-component version rule. These checks validate
exactness offline; they do not query a registry to prove that a version was published.

## Test units: a repo that is not a uv workspace (`pyproject.toml`)

A workspace is planned per `python/*`. Any other repo declares units, so `just test` reruns only what a change reaches:

```toml
[tool.blueprint.test]
coverage = "coverage"      # or "pytest-cov"; absent: no coverage, no floor
floor = 90                 # whole-repo percent, over every unit's data (cached ones too)
pytest-args = ["-n", "auto", "--dist", "loadgroup", "-q"]
env = { COVERAGE_CORE = "sysmon" }
workers = 4                # a workspace: the xdist pool, instead of the runner sizing it to the box; budgeted tests stop competing on a busy host

[tool.blueprint.test.units.ui]
paths = ["python/tests/ui"]
reads = ["src/app/typescript/*.js"]   # files tests read that no import names (JS run under node, fixtures)

[tool.blueprint.test.units.root]
rest = true                   # every test file and folder under the test roots that no other unit claims
```

Every reached test runs in one pass, regardless of duration labels. Old `slow` and `long` markers remain accepted as inert labels;
`[tool.blueprint.test] marks` (or `[test] marks` in blueprint.toml) is ignored and reported by `stack.removed-config-keys` for
`blueprint apply` to delete. Existing partial-suite receipts expire because their selection keys changed. Explicit pytest
arguments still select tests and write no receipts. `test-all` runs every suite.

Inside a declared uv workspace member, `just test`, `lint`, `lint-changed`, `format`, `typecheck` and `deps` select that member, including from its subfolders. `just check` carries the invocation folder into its steps and records no whole-gate pass. Tests keep the normal suite receipts; explicit pytest arguments retain their override meaning. Partial runs never judge the workspace coverage floor. Root, workspace-root, non-member and single-project invocations keep their existing scope.

Normal `just check` stops scheduling tests after the first failure; already running xdist tests may finish and report more failures.
`GATE_TEST_FAIL_FAST=0 just check` runs to the end. `check-all` and `test-all` always run to the end.
In `just check`, lint/type failures cancel the test step and name the failed checks. Green runs remain parallel.
Completed suites retain receipts after a test failure; unfinished tests and deferred lanes do not earn them.
A suite that previously failed on identical inputs and passes on rerun is named as a flake with its failing test IDs.

A unit's `paths` may hold globs (`python/tests/test_*.py`): each is replaced by its sorted matches when the settings are read, so a globbed unit has the key of
the hand-listed one, and a glob that matches nothing is a problem. A unit with `rest = true` owns the test files and folders under the test roots
(`testpaths`, `tests`) that no other unit names, so a new test file joins it without editing the table; it is no unit when nothing is left, and only
one may be `rest`.

`pytest-args` applies to every pytest run, before the CLI's `--pytest-args`.
`env` adds string values to the test processes' inherited environment; the coverage runner's
`COVERAGE_FILE` takes precedence. Invalid types for these keys are ignored. Changing any of
these settings changes every unit's key. `gate test-all` honors them too.

Coverage units use the same resource-sized worker pool as other Python tests, honoring `workers`. Each unit runs its parallel,
serial and quarantine lanes before its coverage data is combined and cached. Worker coverage uses the existing project settings,
including subprocess tracing; consumers need no additional coverage configuration.

The key of a unit hashes its files, every first-party module they import (found by reading the imports), the `conftest.py` above them, the `reads` files,
`uv.lock` and the dependency and pytest/coverage parts of `pyproject.toml`. An import it cannot see (`importlib` with a computed name) goes in `reads`.
A unit whose tests read a file by a computed path (`(root / name).read_text()`) cannot be keyed by that scan and runs every time. `observe = true` on the unit
lets it key on what its own last passing run read instead. The run goes under a recorder (`observe_hook`, a `sitecustomize` that also follows the Python programs
the tests start) that notes every file opened, listed or stat-ed, the folders searched for imports, the programs started and the environment they were given.
The unit's key is its static key plus the content of everything read (and which names exist next to it), the listings and file types looked at, anything read
outside the repository, the binaries of programs started and the environment (volatile variables aside). The unit is then skipped only when none of that
changed. A run leaves no record, and the unit keeps running (the reason is printed), when it wrote into the repository, read git's own files, started git
at the repository, started a Python program the recorder cannot follow (`-I`, `-E`, `-S`, a cleared environment), started a program inside the repository or
with the repository path in its environment that is not a system tool, called native code (`ctypes`, `mmap`, `cffi`, `dir_fd`, `os.fwalk`), or ended without a
complete record. The record is a plain file beside the coverage data: it cannot be trusted against a program with write access to that cache, so a check
that must not trust it (the whole-suite and `check-all` runs, and a trusted check run in a fresh folder) never reads it. Not seen, so not keyed: the clock,
the network, random order, reads before the recorder starts and reads done by native extensions of third-party libraries.
Do not define your own `test` recipe: `gate.recipe-shadowing` fails it unless an `[[override]]` says why (ADR 0033).

`blueprint gate test-all` normally runs `gate test` over every suite and mark with suite receipts ignored: one runner, one plan shape, one queue for the
test slot, so `check` and `check-all` run the same steps and `check` only filters by what changed. A floor applies only when the repo
declares one (`[tool.blueprint.test] floor`, else `[tool.coverage.report] fail_under`; none declared, none judged). With `coverage`
set the units' data is combined as in `test`; without it pytest-cov measures across the stages and one `coverage report` judges the
floor. A repo whose `pytest-args` hold `-p no:cov` and no `coverage` mode gets a notice that the floor was not judged. Pytest arguments
(`just test-all -m slow`) make it an override: no receipts, no floor.

The blueprint release command sets `BLUEPRINT_RELEASE_CHAIN=blueprint-vX.Y.Z`. For an unfiltered workspace `test-all` on a clean HEAD,
this retains passed keyed suites, retries failed IDs from completely executed suites on the same commit and toolchain identity, and
accumulates coverage for that commit. Incomplete suites run in full. Across commits, inherited suite keys can skip tests; with a floor,
an earlier full coverage pass is required, and inherited keys make the current floor unjudged. Serial attempts are assumed; tool identity
uses version metadata, and transient edits restored between clean-tree checks are invisible. Exact reuse boundaries and evidence paths:
[release runbook](../../docs/runbooks/release-blueprint.md).

`fail_under` in `[tool.coverage.report]` is the whole repo's floor: with units, each unit runs under `--cov-fail-under=0` and the
combined data is judged once. A package that tests run against its installed wheel measures 0% unless `[tool.coverage.run]`
sets `source_pkgs = ["<package>"]` and `[tool.coverage.paths]` maps the installed path back to `src/`.

## Run the pinned engine

A recipe calls `uv run blueprint ...` (blueprint is a dev dependency, pinned by the lock), never `PYTHONPATH=<shelf clone>` or `--reference <shelf file>`: a clone
moves with whatever any session has checked out there. `gate.recipe-calls` fails a recipe that does, and one that passes a flag blueprint does not have.

## State: `.config/blueprint.toml`

The canonical location is `.config/blueprint.toml`. The audit still reads a single legacy `docs/blueprint/blueprint.toml` or root `blueprint.toml`; row `layout.blueprint-toml-in-config` fails either legacy location with the exact move (enforced from the pin, ADR 0018). `blueprint apply` moves one valid legacy file without changing its bytes. Multiple locations or malformed TOML stop the apply before it writes anything. A second run on a configured repo writes nothing.

Waiver, override, plugin and edge findings remain audit problems; they do not block setup. Apply refuses non-regular state paths,
symlinks and a `.config` symlink resolving outside the repo. A failed move exits 2 before any later setup write.

When a moved state file declares `[[protected]]`, the owner must approve both paths for the migration's gate run. Apply prints the
exact assignment, for example `BLUEPRINT_PROTECTED_APPROVED=docs/blueprint/blueprint.toml,.config/blueprint.toml` (or
`BLUEPRINT_PROTECTED_APPROVED=blueprint.toml,.config/blueprint.toml` for the root file). The owner supplies that assignment when
running the gate; apply does not grant approval or exempt moved files from protection.

```toml
[profile]                 # overrides what detection finds
kind = "application"      # application | library | infrastructure
surfaces = ["cli"]
traits = ["stores-data"]

# The classification (ADR 0026): what the agent or owner judged about the report's "Facts and evidence".
# A declaration only adds. Claims come from the closed lists: kinds library | application | infrastructure;
# surfaces http-server | mcp-server | cli | web-ui | desktop-app | game; traits deployed | ships-image |
# holds-secrets | stores-data | llm-backed | scheduled-jobs. A claim off the lists, or a blank reason, is a state problem.
[[profile.classified]]    # accept a claim: it joins the profile (surfaces, traits, or the kind)
claim = "mcp-server"
decided_by = "agent"      # detected | agent | owner (default agent)
reason = "a FastMCP server; MCP is its main surface"

[[profile.rejected]]      # silence evidence; never removes a fact
claim = "mcp-server"
where = "python/mcp-bridge/pyproject.toml:11"   # the evidence it rejects; matched by claim and file, so a move to another file is reported again
decided_by = "agent"
reason = "a client library, not a server"

[profile.frameworks]      # framework -> its folder; wins over detection of that framework only, the rest is still detected
godot = "src/Game.Godot"

[settings]
clean-clone-seconds = 120 # gate.clean-clone's budget
allow = ["Bash(custom report:*)"] # repo additions to the read-only rules computed from tool_manifest.toml

```

Use `blueprint exception add override <row>` for a checkpoint exception. `--scope` limits it to a path glob,
`path:line`, or `service:<compose service>`; the check still runs elsewhere. `--project <folder>` limits an override
or waiver to one project. A detection fact uses `blueprint exception add override detection --scope prototype
--reason "throwaway spikes bind nothing" --expires 2027-04-01`.

Excusing a file or folder from detection (`id = "detection"`) is also how to except a whole stack for it: a script kept out of detection is judged by no `stack.shell.*` row.

Replaced shapes: `[[profile.ignore]]` still works and is reported with the `blueprint exception add override` command;
the compose policy's `x-policy-exempt` still
works for now, reported (a notice, a conftest warning) with the command to run; they will stop being honoured. The compose policy reads this same file:
`conftest test --combine --policy policy .config/blueprint.toml <compose files>` with ids `compose.<rule>`
(`privileged`, `host_network`, `docker_socket`, `unbound_port`, `default_network`, `healthcheck`) and
`scope = "service:<name>"`. A scoped override is only read by a check that asks for it (`Context.excused`).
Every report starts, after its header, with the list of all overrides (id, scope, reason, decided by, expiry or ADR).

**Every exception is justified** ([ADR 0022](../../docs/adr/0022-every-exception-is-justified.md)): a non-empty
`reason`, and either `expires` or `adr`. An `adr` cites the decision record (blueprint does not read it); an exception with neither field is a problem the gate reports (exit 1), and it counts for nothing.

**Silencing comments** (`stack.inline-escapes`): per (rule, file), only up to the count in `.config/escapes.json` (written by
`blueprint gate escapes --lock`; shrinks only, judged against the merge-base with the default branch). The same holds for an ignore in a tool's own settings (codespell, coverage, import-linter, shellcheckrc, gitleaks, deptry), counted per
(entry, file) in `.config/setting-ignores.json` as `setting:<tool>.<key>=<value>`.
`just check` and `just preflight` lower repaired counts in these records, `.config/constructs.json` and the changed files' Ruff
entries in `.config/rule-floor.json` before capturing the judged tree. Commit the lowered records with the change. A record
with a new or grown problem stays untouched; pre-push writes nothing. Other tools' counts and approvals keep their behavior.
An owner's approval can cover a violation:

```bash
blueprint exception add approval noqa:S608 --file src/app/query.py --count 1 --reason "the table name is a constant"
```

The rule can also be `plugin-off:<plugin>` or `preset:<axis>:<item>`.

**Comment markers** are comments a program of the repo reads, declared in the same file; `gate comments` leaves them and
removes every other comment. A marker is `# <name>`, followed by one of `values`, or by `names = true` (a comma list of
identifiers), or by nothing:

```toml
[[marker]]
name = "lossy-ok:"
values = ["display", "parse"]
```

That row and `layout.exceptions-confirmed` are sealed: no override, waiver or `[plugins]` switch reaches them.

**Three kinds of record, only two are exceptions** ([ADR 0042](../../docs/adr/0042-blueprint-installs-the-standard-and-restructures-to-it.md)):
an override or waiver is a disagreement with a row, and only the owner grants it in chat; the agent records that answer with
`blueprint exception yes <id> --said "<their words>"`. A declared shape fact (`id = "detection"`: a fixture folder, committed build output) and a ratchet
baseline (`[[ratchet]]` with `baseline = true`, a count that only shrinks) are not exceptions: an agent may write them with no owner
fields, and a row checks them (`gate.ratchets` judges the number; `layout.exceptions-confirmed` skips facts). Bare `blueprint` prints
an `Exceptions:` table of all of them: kind, id, scope, who decided, until, and live or dead (the row passes without it, names no
row this repo runs, or it expired). `exceptions in effect: N` counts the live overrides and waivers only.

A written report's header names the shelf commit and package version that produced it, the checkpoint-set hash,
and the scope: concerns checked, concerns not run, and whether the audit-only checkpoints ran.

## Repo layout and stack roots (ADR 0034)

One code base (node only as a tool) stays at the repo root. Two code bases (own dependencies, tests, build) each live in `backend/` and
`frontend/`; the root holds repo-level files only (justfile, AGENTS.md, `.config/`, docs, deploy files). A workspace appears
when a stack gets its second package, never for one; `python/` holds libraries, never an app; the contract between stacks is a
committed file (an `[[edge]]`).

Sample data belongs only in a manifest project's `python/tests/fixtures/**` or optional `evals/**/fixtures/**`, including workspace members; it needs no exception or owner's yes. Other `fixtures` and `_fixtures` folders are ordinary code. `layout.sample-data` rejects imports into sample data and `conftest.py` or `__init__.py` directly in its fixtures folder; launching a sample repo by path is allowed.

Moving ordinary code into fixtures keeps its inline-silencer and banned-construct checks until the move lands on main
(the gate's base branch). Land the move first; only a later change can treat it as sample data for those checks.
Even an exact rename cannot prove the moved file is data: execution by path and computed imports can still run it,
and the sample-data import guard cannot establish that arbitrary code is never executed. Rename-plus-edit retains
the guard as well; a fixture path is not permission to hide new violations in moved code.

For a repo with rule-floor records and no `[[module]]` declarations, `blueprint apply` offers to declare modules in its
plan and writes them on approval. Existing module declarations are left unchanged; first adoption keeps its existing rules.

The engine finds each stack's root, from its manifest at the repo root or one folder down (never `python/*`, `tests`,
`examples`, dependency folders, or a second folder with its own `pyproject.toml`: two Python folders are two projects, not a backend):

- A stack is judged with its own profile; the python-uv profile's file paths use `{py}` for the Python stack's folder, so a stack in `backend/`
  gets the same rows with the same verdicts as one at the root.
- `blueprint gate render` writes each Python recipe with `[working-directory('backend')]`, and the repo-level recipes (`check`, `steps`,
  `blueprint`, `secrets`, `guard`, `preset`, `render`) as `uv run --project backend ...` from the root, so the root justfile stays the one
  entry. The node recipes already run in their folder (`cd frontend && ...`). A stack at the root renders what it always did, byte for byte.
- Node `openapi` checks generated OpenAPI: a declared Node package with both `openapi.json` and a package script named
  `openapi` runs `pnpm run openapi` in that package after the locked install. The script must regenerate the file in place without
  a database or listening server. Different bytes or a failed script fail the step, naming the regeneration command from the repo root
  (for example, `pnpm --dir server run openapi`). The gate restores the original artifact bytes and permissions even on failure.
  Missing file or script skips the check unless both existed at the gate's Git base; removing either then needs a valid owner approval
  for `node.openapi-removal` scoped to that package's `openapi.json`. Request it with
  `blueprint exception add approval node.openapi-removal --file server/openapi.json --reason "retiring this API"`, ask the owner,
  then record their words with `blueprint exception yes <id> --said "<their words>"`; the existing dated approval format applies.
  Without a known
  base, removal cannot be detected. Non-Node contracts are ignored. The separate generation step reads all repo inputs so sibling workspace
  sources and generator data invalidate its receipt. Removal protection runs in the existing repo-wide `blueprint` step,
  independently of generation-step rendering. Unenrolled packages render unchanged gates; dependency audits keep their narrow inputs. Existing staleness tests may stay.
- `step-inputs.toml` scopes the Python steps (`lint-changed`, `typecheck`, `deps`, `arch`, `test`) to `backend/`, so a frontend edit starts
  none of them. A step that reads outside its folder (a test unit that reads `frontend/*`, a root document to spell-check) is widened in
  the repo's own `.config/gate-inputs.toml`.
- The commit guard, preset-drift, the commit hook, `gate lint`/`spell` (their changed-file selection asks git from the top level), the
  clean-clone `uv sync` and the `generated` steps read and run in the Python folder.

Not read from the Python folder yet: a waiver in `pyproject.toml` (put it in `.config/blueprint.toml`), `blueprint apply`'s writes
to `pyproject.toml`, and a test unit's `reads` that name files outside the folder.

## Concerns in v0.1

| layer | concern | checkpoints |
|---|---|---|
| generic | gate | `one-command` · `runner` (a Makefile-only gate fails: the runner is just, ADR 0023; the graph is read from `just --dump --dump-format json`; a Makefile is not read) · `runs-blueprint` · `no-ci` (no repository has GitHub Actions configuration, ADR 0027) · `hooks-recipe` · `hooks-installed` (audit only) · `guards-have-red-tests` (follows `just check` into pre-commit hooks) · `checkers-wired` · `lfs-binaries` (a repo with LFS patterns: every binary blob is a pointer, read from the blob since `--eol` cannot judge a `-text` file) · `lfs-installed` (audit only: git-lfs and its filter in this clone) · `default-branch` (audit only) · `git-remote` (audit only) · `clean-clone` (audit only) |
| stack | layout | `stacks-in-own-folders` (ADR 0034): one code base stays at the root; with several code bases, libraries use `python/` and `typescript/` (each workspace and its packages inside its language folder), apps use `backend/` and `frontend/`; a node folder that only runs build tools is a tool; the remedy names the `git mv`; waivable (ADR 0018) |
| generic | backlog | `tracker` · `strict-config` (audit only) · `no-tracked-export` · `no-local-override` · `lint` (audit only) · `no-tracker-file` |
| stack | stack/`<stack>` | `profile`, then one row per role: `toolchain` · `formatter` · `linter` · `types` · `dependencies` · `tests` · `coverage` · `spelling` · `architecture`, judged from `profiles/<stack>.toml` (python-uv evidenced, dotnet provisional; the toolchain row also checks every dotnet install against global.json); `python-uv.uv-tool` (audit only): an application's installed uv tool matches uv.lock; `tool-pins`: every tool the repo runs (uv, just, prek, bd, git-lfs, godot) is pinned exactly in mise.toml, locked in mise.lock and installed by a `mise install --locked` recipe, with no second pin beside .python-version, global.json or rust-just (ADR 0024); `agent-cli-pins`: mise.toml pins no self-updating agent CLI (codex, claude code, opencode, gemini; the list is `tools.toml`), and a machine-owned tool such as git takes a floor (`>=`) instead of a pin; `tools-installed` (audit only): each pinned tool on PATH is its pinned version |
| framework | framework/`<name>` | `profile`, then one row per role its profile names (godot, unity, mcp, provisional: framework-version · project-hygiene · binary-assets · build · tests · surface-integrity · architecture · hooks; `embedded-script-lint` projects no row); paths may use `{root}` (the project folder) and globs |
| agent | agents | `instructions` · `bd-metrics-off` · `session-hooks` · `worktrees` · `read-only-allowlist` · `gate-allowlist` |

With `--audit`, a gate row that is failing or not set up (`one-command`, `runner`, `hooks-recipe`, `runs-blueprint`, `clean-clone`) also names any remote-tracking branch (`origin/*`, local refs, no fetch) ahead of the default branch that changes a gate file (justfile, Makefile, hook config), and hands the fix to the owner: merge that branch or remediate on main, not a parallel gate. The branch itself is never checked.

`agents.gate-allowlist` appends `Bash(just check)` and `Bash(uv run just check)` to managed `.claude/settings.json` permissions.
Python stacks also get `Bash(just test *)` and `Bash(uv run just test *)` for the rendered variadic test recipe. Existing rules
and other settings stay; a missing file is created when `[settings] allow` requests settings. Workspace init includes both
allowlists in a new file. Gate checks are exact: a wildcard would also allow a second recipe such as `just check deploy`.

Hooks follow one recipe: prek owns them through `.config/pre-commit-config.yaml` (the root `.pre-commit-config.yaml` is read second, while a repo moves) and bd's five events run
from it (`blueprint apply` writes it, and runs `prek install -c .config/pre-commit-config.yaml` unless `no-hooks = true` in `[settings]`; a clone made before the move re-runs that command); bd never installs hooks itself. Stack recipes (unity-integrity, godot, dotnet-coverage) are copied into `tools/`; the repo owns the copy. Dockerfile pins and Compose safety run from the engine without copying scripts or policies.

Tracked Compose files activate `images` safety checks and the conftest tool pin, with no deployed trait. The shipped policy
checks privileged mode, host networking, Docker socket mounts, ports on every interface and long-running service healthchecks.
Main files are checked with their additions; local Dockerfile HEALTHCHECKs count for `build:` and own `${IMAGE_TAG}` images,
with stage inheritance and build targets. Default networks are allowed. Existing copied policies and recipes keep working.

Dockerfiles require a numbered non-root final USER (also for Compose build targets), and no secrets in ARG/ENV names or COPY
sources. `[gate] image-pins = true` also requires digest pins on `# syntax=`. Diagnostics name the file, line and remedy.
Request exceptions with `blueprint exception add override dockerfile.final_user|dockerfile.secrets|dockerfile.syntax_pin
--scope <file[:line]>` or `compose.<rule> --scope service:<name>` plus a reason and expiry/ADR; confirm through
`blueprint exception yes <id> --said "<owner's words>"`. ADR 0044 records the implemented delivery standard: managed
publishing with smoke and vulnerability checks, audit reports with owner-approved digest updates, and starter files.

`blueprint docker init --project backend --command 'python -m app' --health-url http://127.0.0.1:8000/health`
writes missing starter files for a Python/uv or Node/pnpm service: its Dockerfile and Dockerfile.dockerignore, plus
executable `backend/smoke.sh <image-ref>`. A single project's build context is its folder. `--context .` builds from the
repository root while keeping all three files in `backend/`. Root services keep all three files at root. Existing content
stays unchanged. `blueprint apply` also moves existing misplaced Dockerfiles, ignores and unshared smoke scripts beside
their service, preserving build context and rewriting operational references. Ambiguous ownership, occupied targets and
path-scoped approvals block the move with a diagnostic. Approval paths require a fresh `blueprint image yes` or
`blueprint exception yes`. Shared Compose files, backups and images with no service owner stay in `deploy/`; a repo with no
shared deployment files needs no `deploy/`. Copying frontend build output does not give the frontend a separate image.
Python reads `.python-version` and the mise uv pin; Node reads its mise pin (or `.node-version`/`.nvmrc`) and
`package.json`'s `packageManager`. Pins are read from the project up to the repository root, with `.config/mise.toml`
before `mise.toml`. Lockfiles must already exist. Public image digests resolve over HTTPS at generation time; no daemon
or credential files are used. The smoke script returns zero only after the image's healthcheck passes, and removes its
test container on exit. Project-specific build and runtime changes belong to the generated files' owner.

A stack with no profile, or a role its profile leaves untested, is a **blueprint gap**: reported
every run, never a pass, but left out of the exit code, since the shelf lacks the answer, not the repo.
A new stack is a new `profiles/<stack>.toml`, not code.

## Knowledge and agent docs

Decision records and the glossary belong to `any-knowledge`: `python -m any_knowledge index --write` regenerates the ADR index,
`python -m any_knowledge check --glossary` checks it and the glossary, and `python -m any_knowledge extract` reads a compact
glossary view. Create the source ADRs and glossary yourself; there is no seed verb. Wire checks into the repo's own
`check-extra`. Blueprint owns `docs/agents/` through `blueprint gate render`. An override may cite a decision record with
`adr = "NNNN"`; blueprint does not read it.

A hand-written `AGENTS.md` can adopt the managed block and agent docs through the Plan of bare `blueprint`.
The offer lists every missing `[agents]` value in `.config/blueprint.toml`; supply those values, rerun bare `blueprint`,
then approve its digest with `blueprint apply --approve DIGEST`. Adoption appends the block and preserves the existing
instructions byte for byte. Existing agent-doc files block adoption rather than being overwritten. Declining adoption
leaves audit verdicts and `blueprint gate render` unchanged.

## Survey

The run survey is packaged data, `src/blueprint/survey.toml` (experience, completeness, correctness, cost; closed answers); the skill
fills it into `docs/blueprint/survey.md` after every run. There is no verb for it.

A new checkpoint is one decorated function in the module of the plugin that owns it, `blueprint/concerns/<plugin>/<module>.py`
(each plugin is a manifest, `blueprint/plugins/<id>.toml`, listing its rows and modules; a repo switches one off in
`[plugins]` of `.config/blueprint.toml`), returning a `Finding`, with a passing test and a planted-violation test (`blueprint.testing.Repo`).
Before it merges, review it against the false pass the planted test does not plant:
[docs/runbooks/review-a-blueprint-row.md](../../docs/runbooks/review-a-blueprint-row.md).

Apply resolves unpinned Dockerfile syntax frontends over HTTPS (no Docker daemon); an unreachable registry leaves the file unchanged. Unsafe image findings produce individual plain-language questions with a 180-day end date. Use the printed `blueprint exception yes` or `no` command to record each owner answer; pending entries excuse nothing. Compose `${IMAGE_TAG...}` images are recognised automatically, and explicit pin exemptions still work. General base/Compose pin repair remains deferred for ARG and variable declarations; those pins remain opt-in.

Compose uses the engine safety policy, yamlfmt and Docker Compose schema validation; no dclint is required. Upgrades retain existing dclint pins, lock files and config for custom recipes. Docker Compose is supplied by the host, with no Blueprint version pin. dockerfmt stays at 0.5.4 because 1.0.0 changes formatting verdicts on a2kay.
