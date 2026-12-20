# Clean room: what blueprint, the gate and the skill assume of the host

Bead shelf-nbmm.174. Written 2026-12-20. Research only: nothing was changed in code, no bead filed, candidate beads at the end are proposals.
Machine: macOS arm64, mise 2026.12.4, uv 0.13.13 (shim) / 0.13.0 (`~/.local/bin`), git 2.53.0, bd 1.3.4.
Engine measured: shelf `8238a0fa` (main). Consumer measured: a clone of `fda-docs-agent` (`3ba15e1`, pinned `blueprint-v0.43.10`, no `workspace-init` in it), plus a clone of shelf main for the shelf's own `workspace-init`.

## 0. Method and its limits

- "Clean room" = `env -i HOME=<fresh empty dir> PATH=<a dir of symlinks to only: coreutils, sh, bash, git, uv, mise, bd, and later the mise shims dir of that same fresh HOME> TMPDIR=<fresh>`. Runner: `scratchpad/cr/run.sh` (not committed). Every scenario has its own fresh HOME; every clone is a fresh `git clone`.
- Scrub gaps found while measuring (what this method does NOT isolate):
  - **Gate lease root ignores `$HOME`**: `packages/gate-runner/src/gate_runner/gate_lease.py:128-135` uses `pwd.getpwuid(...).pw_dir`, on purpose (an agent sandbox rewrites HOME). My scrubbed `just check` waited 26 s for a slot held by an unrelated gate of the real account (`gate-runner: waiting for a test slot, held by gate in /private/var/.../blueprint-clone-...`). A real clean machine has no such neighbour; a scrubbed HOME does not give one.
  - Git guessed an author from the OS account and hostname (see 3.7): the account database is host state `env -i` does not remove.
  - The sandbox network was not truly off. `HTTPS_PROXY`/`ALL_PROXY` pointing at a dead port was honoured by git (it failed on a malformed value) but `mise install` and `uv sync` succeeded anyway. So "network off" was only measured through `MISE_OFFLINE=1` and `UV_OFFLINE=1`. Unreachable-proxy behaviour: **untested**.
  - My first PATH had no `bash`: `mise install` of node died with `env: bash: No such file or directory` (exit 127, 4 s). That is my scrub, not a finding; macOS always has `/bin/bash`. Listed only because the message does not name the missing thing's fix.
  - No C compiler on my PATH: see row C2.

## 1. Host assumptions (static inventory)

"Message" = what a user sees when it is missing. Quality: **names fix** (command or action to run), **names problem** (says what, not how), **raw** (tool's own error, nothing about shelf), **silent** (nothing, or a pass).

### 1.1 Tools

| Tool | Version expectation | Read where | Missing: message | Quality |
|---|---|---|---|---|
| git | any; blueprint probes it | `packages/blueprint/src/blueprint/init_hooks.py:33` (`shutil.which("git")`), `.config/blueprint/workspace-init:29,46,107`, `skills/blueprint/trust-first:21`, `base.just:95` (doctor) | doctor: `missing: git is not on PATH`; workspace-init: raw `git: command not found` under `set -e` | doctor names problem; rest raw |
| mise | none pinned (the bootstrap tool; version-dependent, see 3.3) | `workspace-init:57,85`, `trust-first:25`, `base.just:95-106`, `init.py:209,357` | workspace-init: `env: mise: No such file or directory` then `workspace-init: mise install FAILED after 0s: env MISE_IGNORED_CONFIG_PATHS=... mise install --locked`; gate.md step 1: `sh: mise: command not found`; `just check`: `sh: just: command not found` | raw. No file, doc or message says how to get mise |
| uv | pinned by the repo's `mise.toml` once mise ran; before that, whatever is on PATH | `workspace-init:91`, `SKILL.md:21` (`uv run blueprint`), every `just` part (`uv run --project backend ...`), `init.py:187` | `sh: uv: command not found` / via the skill's `trust-first`: `exec: uv: not found` | raw |
| just | pinned in the repo's `mise.toml` (consumer) or the rust-just dev dependency (shelf) | `AGENTS.md:26` ("fresh clone" never installs it itself), `base.just:95` | `sh: just: command not found` | raw. Doc order: `just tools` is the documented step but `just` arrives only from `mise install` (3.1) |
| bd | pinned in `mise.toml` as `github:gastownhall/beads` | `workspace-init:97-98`, `base.just:33`, `init.py:224`, `.claude/settings.json:16,26` | `beads-lint: bd is not installed -- run just tools` (`base.just:33`); direct: `sh: bd: command not found`; `init.py:225`: `beads FAILED: bd is not installed` | `base.just`: names fix (but see 3.2: the fix may not exist); direct: raw |
| prek | pinned in `mise.toml` | `workspace-init:107-108`, `init.py:147,336,451` | `init.py:451` (audit row); direct `command not found` | names problem |
| python3 | 3.11+ (fallback path only) | `SKILL.md:26-27` (`PYTHONPATH=... python3 -m blueprint`) | `sh: python3: command not found` | raw. Also on macOS `/usr/bin/python3` is a stub that opens the Xcode CLT installer |
| C compiler (clang via Xcode CLT) | needed only when a dependency has no wheel: in the shelf, `llama-cpp-python` (via `anyembed[llamacpp]`) | `uv sync` / `uv run` in the shelf workspace | `error: Failed to build llama-cpp-python==0.3.36 ... CMake Error: CMAKE_C_COMPILER not set` (37 s) | raw cmake text, no `xcode-select --install`. My PATH had no cc, so a real Mac with CLT would pass; a Mac without CLT would hit this |
| shellcheck | pinned in the shelf's `mise.toml:8`; **not in fda-docs-agent's `mise.toml`** | `shell.just:8`, `gate.just-shellcheck` row | `scripts: shellcheck is not installed -- run just tools` (`packages/blueprint/src/blueprint/just/shell.just:8`) | **false fix**: `just tools` does not install it where the pin is missing (3.2) |
| jq | unpinned, not in any `mise.toml` | `.claude/settings.json:26` (Stop hook: `bd list ... \| jq -c ...`), same in fda-docs-agent's `.claude/settings.json` | `jq: command not found` printed by the hook at the end of every session; macOS 15+ ships `/usr/bin/jq`, older does not | raw, on every Stop |
| gitleaks, ripgrep, ast-grep, typos, node, pnpm | pinned in `mise.toml` | secrets step, `AGENTS.md` editing rules | via mise only | n/a once mise ran |
| git-lfs | only when the repo uses it | `gate_lfs.py:21,106` | `install git-lfs with the system package manager (apt-get install git-lfs, brew install git-lfs)` | names fix (brew is a non-pinned install; the one place the gate tells a user to use the system package manager) |
| dotnet | only the dotnet stack | `concerns/stacks/stack.py:303-306` (PATH, then `DOTNET_ROOT`) | row not checked | names problem |

### 1.2 Global files and per-user state

| File / state | Read where | Effect | Quality when absent |
|---|---|---|---|
| `~/.config/mise` (user mise config) | deliberately **ignored**: `workspace-init:85-86` (`MISE_IGNORED_CONFIG_PATHS="${HOME:-/}/.config/mise"`, `MISE_SYSTEM_CONFIG_FILE=/nonexistent`), `base.just:104-106`, `gate.md:33` | the owner's global mise tools would make `--locked` refuse; so the repo is already insulated on this axis | fine |
| mise shims dir (`~/.local/share/mise/shims`) on PATH | `tool_pins.py:295-298` row text: "put mise first on PATH: `eval "$(mise activate zsh)"`... or prepend ~/.local/share/mise/shims" | after `mise install`, `just`, `uv`, `bd` are still `command not found` unless the shims dir or `mise activate` is set up; gate.md and AGENTS.md never say so | silent in the onboarding docs; named only in an audit row's fix text |
| mise trust state (`~/.local/state/mise/trusted-configs`) | `workspace-init:57-70`, `skills/blueprint/trust-first`, `mise_trust.py` | see 3.3 | good message, wrong premise |
| `~/.cache/gate-leases` (account home, not `$HOME`) | `gate_lease.py:128-135` | shared across HOME scrubs, by design | n/a |
| `~/.gitconfig` (identity) | none in blueprint; git itself | see 3.7 | git guesses |
| git hooks path / `core.hooksPath` | `init_hooks.py`, `docs/consuming-the-shelf.md` §2 | a global `core.hooksPath` silently disables prek's hooks | audit row exists |
| `~/.claude` | `skills/blueprint` is a user/plugin skill: `${CLAUDE_SKILL_DIR}`, `SKILL.md:21` | a machine without the skill cannot run `/blueprint`; the repo itself (justfile, `uv run blueprint`) works without it | n/a |
| `~/Workspaces/shelf`, `../shelf`, `$SHELF_HOME` | `SKILL.md:25-27` (engine fallback), `docs/consuming-the-shelf.md` §3 (resolver block: "clone it once: `git clone https://github.com/yoselabs/shelf ~/Workspaces/shelf`") | the skill's non-pinned path and the agent loop assume a shelf clone at a fixed path; a consumer's hook that resolves through it is a failing row (`concerns/git_hooks/hooks.py:42,143`) | documented |
| `~/.cache/uv`, `~/.local/share/uv/python` | uv itself | cold: downloads CPython 3.12.16 (24 MB) and every wheel; see timings | silent progress output |
| `.beads` database | bd | git-ignored, never cloned; see 3.4 | silent pass in some paths |

### 1.3 Environment variables

| Var | Read where | Meaning | Missing |
|---|---|---|---|
| `PATH` | `model.py:423,452`, `init.py` (`shutil.which(..., path=env.get("PATH"))`) | every probe goes through the caller's PATH | tool "absent" |
| `HOME` | `workspace-init:86` (`${HOME:-/}`), `trust-first:25`, `mise_trust.py:31` | abbreviation expansion, ignored-mise path | handled (`:-/`); `mise`, `uv`, `git --version` ran with `HOME=/nonexistent` (tested 3.8) |
| `BD_DISABLE_METRICS` | `workspace-init:98`, `base.just:36`, `.claude/settings.json:3`, `concerns/beads/agents.py:46` | silences bd telemetry prompt | unset: `bd bootstrap` prints a telemetry notice (observed), still exits 0 |
| `MISE_TRUSTED_CONFIG_PATHS`, `MISE_IGNORED_CONFIG_PATHS`, `MISE_SYSTEM_CONFIG_FILE` | `workspace-init:85`, `AGENTS.md:26`, fda `AGENTS.md:21` | trust and insulation | handled |
| `SHELF_HOME` | `SKILL.md:25` | engine location | fallbacks |
| `GATE_*` (`GATE_SLOTS`, `GATE_LEASE_ROOT`, `GATE_STEP_BUDGET`, `GATE_BUDGET`, `GATE_STALE_AFTER`, `GATE_WAIT`, `GATE_HEARTBEAT`, `GATE_HEAVY_SLOTS`, `GATE_STEP_LIMIT`, `GATE_RUNNER_FULL`, `GATE_DETAIL_DIR`, `GATE_OPENS_LOG`, `GATE_READS_ROOT`, `GATE_VERBOSE`) | `gate_runner/cli_steps.py:31-96`, `gate_lease.py:111,130,186`, `opens.py:28-29`, `gate_runner_python/cli.py:34,53` | tuning knobs | all have defaults (checked at the cited lines) |
| `BLUEPRINT_TIMEOUT`, `BLUEPRINT_SYSTEM_ROOT`, `BLUEPRINT_PYTEST_TEMP_FILES` | `model.py:450,374`, `pytest_temp.py:57` | tuning, tests | defaults; a timeout message names `BLUEPRINT_TIMEOUT` (`model.py:474`: good) |
| `TMPDIR`, `XDG_CACHE_HOME`, `DOTNET_ROOT`, `GIT_SSH_COMMAND` | `pytest_temp.py:32`, `gate_lease.py:132`, `stack.py:306`, `backlog.py:330` | locations | defaults |
| `UV_*`, `MISE_OFFLINE` | tools themselves | offline mode | n/a |

### 1.4 Network calls

| Call | When | Fails how |
|---|---|---|
| `mise install --locked`: GitHub release downloads (ripgrep, just, node, pnpm, uv, gitleaks, prek, ast-grep, typos, bd) | onboarding, `just tools` | `MISE_OFFLINE=1`: `github:gastownhall/beads@1.3.4: offline mode is enabled` (names the mode, not the fix) |
| `mise lock` ("70 targets checked") | `mise install` without `--locked` (observed), `init.py:359` after writing `mise.toml` | silent network use during a plain install |
| `uv sync` / any `uv run`: PyPI wheels, CPython download, and the shelf **git+https** dependency (`github.com/yoselabs/shelf` at a tag; public, no credentials needed in this run) | first `just check` | `UV_OFFLINE=1`: `No interpreter found for Python 3.12 ... a managed Python download is available for Python 3.12, but uv is set to offline mode` (names the cause) |
| `bd bootstrap`: pulls `refs/dolt/data` from `origin` | beads repos | unreachable origin: **exits 0, `Created fresh database`**, an empty tracker (3.4) |
| `bd` dolt auto-push (`dolt.auto-push: true`) | every bd write | `Warning: dolt auto-push failed: ... remote 'origin' not found` printed in the middle of the first `just check` (this clone's origin was a local path; on a GitHub clone the same line appears when the push is refused) |

No other network call found in the blueprint engine: no `curl`, `wget`, `gh`, `docker` in `packages/blueprint/src` (grep over `run("...")`/`which`).

## 2. Cold run (dynamic)

Consumer: `fda-docs-agent` clone. The consumer's documented onboarding (its `AGENTS.md:21`): `export MISE_TRUSTED_CONFIG_PATHS=$PWD` (or `mise trust`), `just tools`, `chmod 700 .beads && bd bootstrap --yes`, then `just check`. Seconds are wall clock, network warm-able (GitHub CDN), so treat as a lower bound for a slow link.

### 2.1 All prerequisites present, fresh HOME (baseline)

| # | Step | Secs | Result |
|---|---|---:|---|
| 0 | `just tools` before anything | 0 | `sh: just: command not found` (rc 127). First failure of the doc'd path. No pointer to mise |
| 1 | `mise install --locked` (10 tools) | 7 | ok |
| 2 | `just tools` again, mise shims **not** on PATH | 0 | `sh: just: command not found` (rc 127): installed, still not found |
| 3 | `just tools` with the shims dir on PATH | 6 | ok (pnpm install of the frontend, 5 s) |
| 4 | `chmod 700 .beads && bd bootstrap --yes` | 5 | ok: `Created fresh database with prefix "fda"` plus a telemetry notice |
| 5 | `prek install -c .config/pre-commit-config.yaml` | 0 | ok |
| 6 | `just check` (cold: CPython download, venv, shelf git dep, 58 wheels) | 85 | **3 steps red**, 14 green. Cold-start cost to first red/green verdict: ~110 s end to end (7 + 6 + 5 + 85) |

The three reds are one cause: **shellcheck is not pinned in fda-docs-agent's `.config/mise.toml`** (tools: node, pnpm, uv, just, gitleaks, prek, ripgrep, ast-grep, bd, typos). On the owner's machine shellcheck exists in the global mise tools (`which shellcheck` -> `~/.local/share/mise/shims/shellcheck`), so it has always been green here.

| Red step | Message | Names a working fix? |
|---|---|---|
| `repo:scripts` | `scripts: shellcheck is not installed -- run just tools` (`shell.just:8`) | No: `just tools` was run in step 3 and does not install it |
| `backend:test` (`test_shell_check[export_test.sh]`, `[smoke.sh]`, `[sync_test.sh]`, 50 s) | pytest `AssertionError` | No: nothing names shellcheck; the log has to be read |
| `repo:blueprint` | `🔒 gate.just-shellcheck -- not checked: shellcheck is absent ... -> run just tools (shellcheck is pinned in mise)` then `94/110 passing`, exit 2 | No, and the text is false for this repo: it is not pinned in this repo's mise |

Also in step 6: one 26 s wait for a test slot held by an unrelated process (see 0), and a bd line `Warning: dolt auto-push failed: ... remote 'origin' not found` in the middle of the gate output.

### 2.2 One prerequisite removed at a time

| Missing | Where tried | First failure (exact) | Secs | Names the fix? |
|---|---|---|---:|---|
| mise | shelf clone, `sh .config/blueprint/workspace-init` | `env: mise: No such file or directory` / `workspace-init: mise install FAILED after 0s: env MISE_IGNORED_CONFIG_PATHS=... mise install --locked`, exit 1 | 1 | No: "FAILED" echoes the command; nothing says mise is not installed or how to get it |
| mise | doc'd step 1 (`mise trust --yes`) | `sh: mise: command not found` | 0 | No |
| mise | `just check` | `sh: just: command not found` | 0 | No |
| uv | skill: `sh trust-first uv run --project backend blueprint --repo .` in a repo whose mise config is untrusted | `blueprint: mise config .../.config/mise.toml is untrusted, so every mise shim (uv, just, bd) refuses here; read it, then run: mise trust --yes .../.config/mise.toml`, exit 3 | 1 | Yes for the trust problem (but see 3.3: the premise is wrong for this mise). The absent uv itself is not named |
| uv | PATH without uv and shims, `just` via shims | `mise ERROR` lines: mise refuses on the untrusted config | 0 | Names `mise trust` |
| python3 | skill's non-pinned fallback `python3 -m blueprint --help` | `sh: python3: command not found` | 0 | No (the fallback is dead without Python 3.11+, and `SKILL.md:27` says so only as "(Python 3.11+)") |
| bd | `bd bootstrap --yes` with bd off PATH | `sh: bd: command not found` | 0 | No |
| bd | not bootstrapped (present, never run) | `just check` blueprint row: `backlog.sync-remote` fails (this clone's origin has no `refs/dolt/data`); a clone from GitHub would differ | 59 (audit) | partial |
| mise trust | fresh clone path, `mise ls` / shim | `mise ERROR error parsing config file: .../.config/mise.toml` / `Config files in ... are not trusted.` / `Trust them with 'mise trust'. See https://mise.jdx.dev/cli/trust.html` | 0 | Yes, via mise |
| mise trust | shelf `workspace-init` in a fresh HOME | `workspace-init: mise config is untrusted ... Nothing was changed.` ... `Fix: read .config/mise.toml, then run: mise trust --yes .config/mise.toml` ... `Then re-run`, exit 3 | 0 | **Yes, the best message in the set** |
| git identity | `git commit -qm t` in a fresh clone, no `user.*`, fresh HOME | **no failure**: commit made as `Denis Tomilin <iorlas@dtomilin-mwg.shrimp-boa.ts.net>` (git derived name from the OS account, email from the hostname) | 0 | n/a: silent wrong identity (3.7) |
| network (offline mode) | `MISE_OFFLINE=1 mise install --locked` | `github:gastownhall/beads@1.3.4: offline mode is enabled` | 0 | Names the mode only |
| network (offline mode) | `UV_OFFLINE=1 uv sync --locked` | `error: No interpreter found for Python 3.12 in managed installations or search path` / `hint: A managed Python download is available for Python 3.12, but uv is set to offline mode` | 0 | Yes (cause) |
| network (origin unreachable) | `bd bootstrap --yes`, origin = `https://127.0.0.1:9/x.git` | **exit 0**: `Created fresh database with prefix "fda"` | 6 | No: a silent empty tracker |
| compiler | shelf `uv run blueprint --help` with no cc on PATH | `error: Failed to build llama-cpp-python==0.3.36 ... CMake Error: CMAKE_C_COMPILER not set, after EnableLanguage` | 37 | No |
| no HOME dir | `HOME=/nonexistent mise --version; uv --version; git --version` | all ran | 0 | n/a (version probes only; install not tried) |
| (not run) | a shelf `workspace-init` full run, `just check-all`, a private shelf repo needing credentials | untested: the shelf's own clone `uv sync` was stopped at the llama-cpp compile and not retried with a compiler on PATH; the GitHub dependency was public, so the credential case is untested | | |

Timings of the pieces that did run to success in a cold HOME: `mise install --locked` 7 s (10 tools) in two separate homes (7 s, 8 s); `uv sync --locked` of fda `backend/` cold 15 s; `bd bootstrap` 4-6 s; `prek install` under 1 s.

## 3. Findings

### 3.1 The documented first command cannot run on a clean machine
`AGENTS.md:26` / `docs/agents/gate.md:33` start with `mise trust --yes && ... mise install --locked`. That works only if mise is already installed; nothing says how to get it (brew, a release download, an installer). The consumer's doc (fda `AGENTS.md:21`) starts with `just tools`, where `just` does not exist until mise installs it: `sh: just: command not found`. After a successful `mise install`, `just`, `uv`, `bd` are still not found until the shims dir is on PATH or `mise activate` is in the shell rc (`tool_pins.py:295-298` says it, but only inside an audit row, only when a drift row fails). An agent in a fresh sandbox does not have `mise activate` in its shell, so every post-install `just ...` fails unless the agent knows to prefix PATH or use `mise exec --`. Two documented steps, two bare `command not found`. Cost: 2 of the first 3 failures.

### 3.2 A missing pin has a "run `just tools`" message that cannot work
`shell.just:8`, `base.just:33` and the `gate.just-shellcheck` row all tell the user to `run just tools`. `just tools` installs what the repo's `mise.toml` pins. fda-docs-agent uses shell scripts, yet its `mise.toml` has no shellcheck; the standard row that would catch the missing pin (`stack` / `tools` rows) passed (105 pass on the owner's machine) because the owner's machine has shellcheck from global mise state. The clean room is the only place the gap appears, and then as three unrelated-looking reds (one a bare pytest assertion). Hidden global state turned a defect into a green on the owner's host. The same pattern exists for `jq` (unpinned; `.claude/settings.json:26`) and for `git-lfs` (told to use brew).

### 3.3 `workspace-init`'s trust gate guards something mise 2026.12.4 already does
`workspace-init:51-70`, `trust-first`, `mise_trust.py`, `SKILL.md:21` and `gate.md:30` rest on one premise: until the owner trusts the config, every mise shim refuses and `mise install` is the owner's yes. Measured on mise 2026.12.4 with a tools-only config:
- `mise trust --show` -> `untrusted`; `mise ls` -> refuses with `Config files ... are not trusted.`
- `mise install --locked` (and `mise install ripgrep`) -> **runs, then `mise trust --show` says `trusted`**. Reproduced in three fresh HOMEs (`u`, `y`, `t`). `mise install` trusts the config as a side effect.
- `just tools` itself begins with `mise trust --yes .` (`base.just:105`).
So the diagnosis and exit 3 (`workspace-init:57-70`) block a path that the very next command, or the gate's own `just tools`, takes without asking. Two possible readings, both bad: either the "owner's yes" rule is a fiction in the tools (the config can in fact run code only via `env`/templates, which this one lacks; mise appears to trust code-free configs on install), or the rule is real and `base.just:105` and the docs' step 1 break it. The messages are good; the policy under them is inconsistent. I did not test a config that has `[env]` or templates (would be the case where trust truly matters); that is the one test that settles it.

### 3.4 beads: a clean room gets an empty tracker and a green
`bd bootstrap` against a missing or unreachable origin exits 0 with `Created fresh database` (tested both an unreachable URL and a local path origin). `base.just:34-38` already knows this ("A clone with no (or an uninitialized) database lints 0 beads and exits 0; that is no pass") and `workspace-init:99-103` warns; fda `AGENTS.md:21` documents "bd lint passes vacuously". The warning exists only in `workspace-init`, which a consumer pinned at `blueprint-v0.43.10` (fda) does not have; its `.claude/settings.json` runs `bd prime --hook-json` instead. So the clean room produces the "silent" quality in the table above for exactly the consumer that was onboarded most recently.

### 3.5 Version probes read the host, not the repo
`init.py:197-213`: onboarding writes `mise.toml` pinning "each tool the repo runs at the version found on PATH", and returns `[]` (writes nothing, no message) when `lines` is empty (`init.py:204-205`). On a clean machine no tool is on PATH, so `blueprint apply` writes **no `mise.toml` and no lock**: the onboarding result depends on what the onboarder's machine already has. Not run end to end here (fda is already onboarded; the file reading above is the evidence): marked **static only**.

### 3.6 Lease root and `TMPDIR`
`gate_lease.py:128-135` keys the lease off the account's real home on purpose; a HOME scrub does not isolate it (0). Good for two real gates on one box, wrong for anyone expecting a hermetic run. `pytest_temp.py:32` keys on `getpass.getuser()` and `TMPDIR`. The gate's clean-clone step used `/private/var/folders/...` while `TMPDIR` was set to the fresh HOME: the clone step does not follow `TMPDIR` on macOS (observed in the lease holder path). **Inference**, not proved (the path may come from `tempfile` caching at import).

### 3.7 Git identity: silent, wrong, not empty
With no `user.name` / `user.email` anywhere, `git commit` succeeded and recorded an identity guessed from the OS account (GECOS full name) and the machine hostname. A clean-room agent commit is therefore attributed to a made-up address and the commit guard / `Co-Authored-By` rules are never reached. Blueprint itself sets a throwaway identity only for its own audit clone (`audit_clone.py:82-86`).

### 3.8 What the repo already gets right
- The user's mise config is excluded everywhere it matters (`workspace-init:85`, `base.just:104-106`): a clean `~/.config/mise` and a loaded one behave the same.
- `--locked` plus `.config/mise.lock` made mise installs identical across 4 fresh homes (10 tools in 7-8 s, same versions).
- `uv sync --locked` made the venv identical (58 packages) with no `uv.lock` change.
- `workspace-init` untrusted diagnosis (2.2): states what, why, the exact command, and what to run next.
- `BD_DISABLE_METRICS` is set where bd runs from the gate and hooks.

## 4. Fix list, ranked by first-run failures removed

Counted against the 2.1 / 2.2 first failures on a machine that has git only (the realistic clean sandbox): 7 distinct first failures.

| Rank | Fix | First failures removed | Notes |
|---:|---|---:|---|
| 1 | One documented bootstrap that states "install mise (how), put the shims dir on PATH (one line), then `sh .config/blueprint/workspace-init`" in `AGENTS.md`/`gate.md`/consumer docs; and make `workspace-init` itself print "mise is not installed: <how>" and export the shims dir for its own child commands | 3: `mise: command not found`, `just: command not found` x2 | one doc line plus 6 script lines; shipped in blueprint, not hand-written per consumer |
| 2 | Blueprint pins (or fails a row for) every tool its own recipes `command -v`: `shellcheck`, `jq`, `bd`, `prek`, `gitleaks` in the render's `needed()` set, so a repo with `.sh` files fails `stack.tool-pins` on the owner's machine too; and rewrite "run `just tools`" messages to say "pin X in `.config/mise.toml`" when X is not pinned | 3: the shellcheck red x3; also removes 1 hidden-state green | highest value per line: turns a clean-room-only failure into a visible one |
| 3 | `bd bootstrap` empty result is a failure, not a pass: `beads-lint` and the audit already detect "0 beads"; make `just check` red with the `git ls-remote origin refs/dolt/data` hint, in the rendered justfile part (every consumer, not only those with `workspace-init`) | 1 silent green | |
| 4 | Decide the trust policy once (3.3), test the `[env]`/template config case, then either drop the diagnosis for code-free configs or remove `mise trust --yes .` from `base.just:105` | 0 failures, removes a contradiction a reviewer or new agent will hit | settles whether `trust-first` (a script per consumer: 1 file) is needed at all |
| 5 | `blueprint apply` on a machine with missing tools: say "no mise.toml written: tools not found on PATH: a, b, c" instead of writing nothing (`init.py:204-205`) | 1 silent no-op | static only |
| 6 | Say once what the host needs that is not in mise: Xcode CLT (shelf workspace only, llama-cpp), `bash`, `/usr/bin/jq` | 1 (compiler, shelf only) | one table in `docs/consuming-the-shelf.md` |
| 7 | `git` identity: refuse to commit when identity is guessed (`user.useConfigOnly=true` in the rendered/hook config, or one-line doctor row) | 0 first failures, prevents a wrong-author commit | `doctor` (`base.just:90-100`) is the place |

## 5. Candidate beads (proposed, NOT filed)

1. `blueprint: workspace-init and the docs start from a mise that may not exist` (mise-missing message, shims-on-PATH, one bootstrap doc), rank 1.
2. `blueprint: every tool a recipe probes is a pinned row` (shellcheck, jq; fix false "run just tools" text), rank 2. Acceptance: a repo with `.sh` and no shellcheck pin fails `stack.tool-pins` on a machine that has shellcheck globally.
3. `blueprint: empty bd bootstrap is red in just check, not only in workspace-init`, rank 3.
4. `research/decide: mise trust policy`: test `[env]` and template configs; then align `workspace-init`, `trust-first`, `base.just:105`, `SKILL.md:21`. Ranks 4.
5. `blueprint apply: a missing tool says so instead of writing no mise.toml` rank 5.
6. `docs: host prerequisites table (Xcode CLT, bash, jq) in consuming-the-shelf.md`, rank 6.
7. `doctor: warn on guessed git identity` rank 7.
8. `research: a truly offline clean room` (a network namespace or `pfctl` block; this run only saw offline modes): proxy vars were not honoured by mise or uv here.

## 6. "Clean room" as design method (the other reading)

If the owner meant clean-room design (building a thing without looking at the existing code), that changes the blueprint-next plan in five ways:
- The upgrade-and-run contract would be specified from a fresh consumer's point of view (one command, no per-repo scripts) and then compared with `workspace-init`, `trust-first`, `shell.just`, `init.py`, instead of refactoring them. Findings above (the premise in 3.3, the PATH-dependent pins in 3.5) are exactly what a spec written first would not have contained.
- No reading of `tools/onboard`'s or `trust-first`'s existing shape: they are two scripts for one problem, and a fresh design would fold them into one engine command (which is what finding 3.3 argues is possibly unneeded).
- Every message in 1.1 would be written from the 2.2 "names fix?" test first, not appended to a failing row.
- Cost: a clean-room redesign discards tested behaviour (receipts, locked rows, the clean-clone gate); only worth it for the bootstrap layer (fewer than 200 lines in `workspace-init` + `trust-first` + `mise_trust.py`), not the engine.
- Verdict: do the host clean-room research above first (cheap, measured); a clean-room design of the bootstrap layer is an optional follow-up after ranks 1-4 land.
