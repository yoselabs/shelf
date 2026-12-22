---
id: 0024
title: mise pins every repo tool, locked
statement: Tools with no native channel are pinned exactly in mise.toml, locked; a stack-native tool is a locked dev dependency, never fetched at gate time.
concerns: [stack, gate]
status: accepted
decided_by: owner
updated: 2026-12-18
distilled_into: blueprint stack.tool-pins, stack.agent-cli-pins, stack.tools-installed (concerns/tool_pins.py); the shelf's mise.toml, mise.lock and `just tools`
---

# 0024 — mise pins every repo tool

## Decision

`mise.toml` pins uv, just, prek, bd and framework editors (Godot) at exact versions; `mise.lock` holds
per-platform checksums; `mise install --locked` is the one install command, run by a `just tools` recipe
with the user's own and the machine's mise configs ignored (`MISE_IGNORED_CONFIG_PATHS`, `MISE_SYSTEM_CONFIG_FILE`: their `latest` tools would make
`--locked` refuse). mise reads `global.json` for .NET instead of a second pin, and installs no Python
(`.python-version` is uv's). Where just is the `rust-just` dev dependency (ADR 0023) mise does not pin it
again: one pin per tool. git-lfs is not pinned here: it comes from the system package manager (History, 2026-10-12). mise's tasks and env features are not used. Blueprint checks the pins without network and,
in the audit, that installed versions equal them.

Why: tools drifted across machines (bd 1.1.2 vs 1.3.1 migrated a shared database), and just is not
preinstalled outside Python repos.

Amended 2026-11-20: the pin covers what builds or tests the repo (uv, just, prek, bd, gitleaks, editors). Agent CLIs
(codex, claude code, opencode, gemini) are never pinned: they update themselves on each person's machine, so an exact
pin is false the day they do and fights macOS and NixOS installs. A machine-owned system tool (git) gets a minimum
(`git = ">=2.40"`), not an exact pin; the audit checks the installed version meets it. `stack.agent-cli-pins` flags a
pinned agent CLI (list: `blueprint/tools.toml`); as a new checkpoint it fails from the pin bump that brings it (ADR 0018; a waiver waits).

Amended 2026-12-18 (owner, shelf-nbmm.17): a tool the stack ships through its own channel is installed there, not by mise. Python tools (ruff,
pyrefly, import-linter, codespell, deptry, pytest) are dev dependencies locked in `uv.lock` and run as `uv run --locked <tool>`; JS tools are
`devDependencies` run with `pnpm exec`. mise keeps only what has no native channel (uv itself, just, prek, bd, gitleaks, rg, ast-grep, shfmt,
shellcheck, the editors). A gate recipe never fetches a tool at run time (`uv tool run`, `uvx`, `uv tool install`, `pipx`, `npx`, `pnpm dlx`):
that writes the machine's global tool directory and needs a network, which a sandboxed worker has neither of. `tools.locked-tools` fails such a
recipe, and the python-uv profile no longer accepts `uv tool run ruff@x` as the gate running ruff. Open: whether `uvx` has any use outside recipes
(owner: "maaaaybe"); an advertised version per tool with a locked-parity row is shelf-nbmm.116.

## Rejected

- proto: third-party .NET plugin that cannot read global.json, hand-written plugins, unstable lockfile, trust step.
- aqua: no .NET or mono Godot without a local registry and policy; duplicates every pin.
- Native pins only: leaves just, prek, bd and the Godot editor unpinned (still true: the 2026-12-18 amendment applies native pins only where the stack ships the tool).

## History

- 2026-10-11: proposed after the trial (`docs/research/blueprint-skill/research/toolchain-installer.md`).
- 2026-10-11: accepted by the owner; shelf-1y4.19 builds the pin checks and pins the shelf and lifesim.
- 2026-10-11: built (shelf-1y4.19): the install recipe is `just tools`, since `bootstrap` already names consumer onboarding; just stays with uv where rust-just pins it.
- 2026-10-12: git-lfs leaves mise: its shim breaks git clone in an untrusted checkout (lifesim audit).
- 2026-10-27: gitleaks leaves the pins (owner: remove gitleaks everywhere); blueprint's `secrets.scanner` checkpoint and the tool-pin rule for it are removed. The sops checks stay.
- 2026-11-20: gitleaks returns to the pins (mission blueprint-multi-stack-contracts, task 6). The 2026-10-27 removal paid for a full-history scan in the gate; the scan now covers only staged or changed code (`python -m blueprint.secret_scan staged|range|full`), and `secrets.scanner` checks the pin and that a hook or the gate runs it.
- 2026-11-20: amended (shelf-y4je, owner): agent CLIs are never pinned; machine-owned tools get a floor.
- 2026-12-03: amended (shelf-aawb, owner): every repo with a code stack pins ripgrep (rg) and ast-grep, locked; agents search with rg and bulk-edit with ast-grep, and an unpinned one sends them hunting for a binary on disk. `stack.tool-pins` requires both; `stack.tools-installed` asks their version.
- 2026-12-18: amended (shelf-nbmm.17 owner decision, shelf-nbmm.103): stack-native tools are locked dev dependencies; mise only for tools with no native channel; recipes never fetch a tool.
- 2026-12-22: owner ruling ("Yes to all four"): yes, the engine may leave the consumer's dependency lock, conditional on the spike (shelf-nbmm.221.3: green `just check` in a fresh untrusted clone, and the app's lock unchanged by a tooling bump). The decision text changes when the spike is green.
