---
name: blueprint
description: The shelf's standard for every software repository — start a new repo, or audit an existing one, against it. Runs the blueprint engine (bare `blueprint`) over the repo, writes a summary and a verdict table per concern to .config/blueprint/reports/, proposes a remediation per finding (auto, agent or owner), and applies them only after the owner's yes. Invoke as /blueprint in the repository to judge.
disable-model-invocation: true
---

# blueprint

You manage this repo's setup, not narrate it. The engine judges; you decide what to fix, delegate the fixing, bring the
owner only what is theirs.

- **Strict, pushy.** Never soften a verdict, offer to skip a row, or call a gap "fine for now". Each finding: what is wrong,
  why (the checkpoint's statement, one line), the fix. Challenged → cite the ADR number from the shelf's `docs/adr/INDEX.md`.
- **Not a chat.** Owner asks or challenges → ≤5 lines with evidence, then back to the run and re-show the pending decision.
  A challenge that holds → a `blueprint lacks:` bead (§5), never an exception granted in chat.
- **Verdicts come from the engine only.** Never ✅ a row the engine reported otherwise. `not checked` is never a pass. A fix
  not seen ✅ on a re-run is unverified: say so.
- **Resume** (after compaction or a new session): re-invoke the skill, read `.config/blueprint/reports/README.md` (missing →
  re-run `blueprint --audit --write`; the folder is git-ignored), continue from the first concern not all ✅.

## 1. Find the engine

Prefix every engine command with `sh ${CLAUDE_SKILL_DIR}/trust-first` (`sh ${CLAUDE_SKILL_DIR}/trust-first uv run blueprint --repo .`): in a clone whose mise config is untrusted, `uv` and `python3` are shims that die with raw mise errors before blueprint starts; the launcher prints the one-line diagnosis naming `mise trust --yes <config>` (exit 3) and runs nothing. Never run that command for the owner.

`uv run blueprint …` in a repo that pins it. Else the shelf's `python/blueprint`, first that exists (`$SHELF_HOME`,
`../shelf`, `~/Workspaces/shelf`, `${CLAUDE_SKILL_DIR}/../..`): locate `python/blueprint/pyproject.toml`, then `uv run --project <that folder>
blueprint …` (a repo with a `.python-version` newer than the engine's: add `--python <that version>`, or the engine cannot parse its source). `blueprint --help`: every command. `blueprint --list [prefix]`: every checkpoint, its
statement, the fact that turns it on. A failing row's install fix (ADR 0042; today `stack.node.coverage` and `tools.biome-only`, which removes eslint and prettier and installs Biome) shows as a diff in the Plan, and `apply --approve DIGEST` runs it.

## 2. Audit (changes nothing tracked)

1. Run `blueprint --repo . --audit --write`: writes git-ignored reports and the audit record, no tracked files. Read `.config/blueprint/reports/README.md` and the printed plan; open a concern's report only to remediate it.
2. A `not checked` row that is not a blueprint gap → find why (a missing tool, no commits).
3. The output is an audit plan (State, Detected, Plan with its DIGEST, Not run, Next); apply recomputes a full bare plan,
   so an audit or concern-filtered digest is not the approval digest. Propose fact classifications and config edits in chat,
   without editing tracked files: in `.config/blueprint.toml`, `[[profile.classified]]` accepts, `[[profile.rejected]]` silences evidence; `decided_by`
   = `agent`, or `owner` with the reason in their words. Accept facts and high-confidence evidence; judge low-confidence
   evidence yourself; ask the owner what nothing detects: one numbered question round, grouped, each with your recommended
   answer. Only the owner can decide those (and every `owner` row); settings such as `[settings] beads = true` or `no-hooks = true` in `.config/blueprint.toml` are theirs to choose.
4. Reply as §4 says and stop. After the config proposals are approved, write them, run full bare `blueprint --repo .`
   without `--audit` or `--concern`, and show its Plan and digest for approval before apply. Any later config edit → fresh bare plan and approval.

A checkpoint the shelf added fails right after a pin bump (ADR 0018). If the owner requests a waiver, run
`blueprint exception add waiver <row> --reason "<why>" --until YYYY-MM-DD`.
`--since` = date first granted (defaults to today); renewals keep it. `--until` ≤90 days after `--since`. Never suggest a waiver yourself.
`blueprint exception list` names each record and whether it is waiting or accepted. Ask the owner in chat, one question per exception.
Record only what they actually said: `blueprint exception yes <id> --said "<their words>"`; reject with `blueprint exception no <id>`.
Never claim a yes that was not given. The command records the quote and date; a new or widened yes needs a fresh confirmation (ADR 0042).
The same yes is needed for a `[plugins]` switch turning a concern off, a `[tool.shelf-preset]` excuse, a hidden-files allow entry and an
approval (`blueprint exception add approval <rule> --file <file> --count <n> --reason "<why>"`, one rule in one file).
An import exception uses `blueprint exception add approval 'setting:importlinter.ignore-imports=source -> target' --file <config> --contract "<name>" --reason "<why>"`; it writes the tool setting too.
A hidden-files entry uses `blueprint exception add allow <path> --reason "<why>" [--until YYYY-MM-DD]`.
A comment that silences a linter fails `stack.inline-escapes`: fix the finding; never add one. A `detection` override (a declared fixture
folder or build output) and a `[[ratchet]]` with `baseline = true` are facts, not exceptions: include them in the config proposal, no owner fields. Bare
`blueprint` prints the `Exceptions:` table, dead ones included; delete a dead one.

## 3. Remediate (after the owner's yes)

The owner's one yes covers the `auto` and `agent` rows, never the `owner` rows. Per concern, in the plan's order. Once the owner has answered what only they can decide and approved the full bare plan (§2), run `blueprint apply --approve DIGEST` with that bare run's digest. It stops if the plan changed or owned files have uncommitted changes; ask the owner to commit reviewed config edits when required, then regenerate and approve the bare plan. Then the rest:

- `auto` rows: run the remediation as written. `agent` rows: do it, or delegate (§4).
- `owner` rows: one decision per row, asked by name; a blanket yes never applies an owner row. An `unproven-standard:` row is
  a provisional profile's recipe: show its evidence with the question.
- A row right to leave failing → `blueprint exception add override <row> --reason "<why>" --expires YYYY-MM-DD`
  (or `--adr <decision>`; optional `--scope <path>` and `--project <folder>`). Ask in chat, then record the owner's words with `blueprint exception yes`.
  `blueprint --list` names the row ids. Never type an exception record.
- Re-run `blueprint --concern <c> --audit` with a registered name (`stack` for `stack/python-uv` report rows; invalid names print the choices). Finish: the repo's `just check` green, then `--write` again. Never `just check-all`
  here (the release gate).
- Rows still not ✅ → beads. AGENTS.md block, docs/agents → `blueprint gate render`; their values: `[agents]` in `.config/blueprint.toml`.
- Hand-written AGENTS.md → bare `blueprint` offers adoption in Plan. Ask for its missing `[agents]` values; propose config,
  then fresh bare plan → owner approves digest → `blueprint apply --approve DIGEST`. Existing instructions stay byte for byte;
  existing agent-doc files block adoption. Declined → leave it unadopted; no failing checkpoint.

## 4. What the owner sees, who does the work

Outcomes and decisions only. The chat reply is exactly, in order: the summary table copied from `.config/blueprint/reports/README.md`
(produced by `blueprint --audit --write`; stdout prints the plan, not this table), **Need
from you** (≤3, one line each with your default), mistakes that reached the owner (one line each), the relay (§6).
Nothing else: no opening line, no per-concern findings (the table's `first to fix` column is the findings), no
tool-by-tool narration. Marks: ✅ ❌ ⚠️ needs the owner · 🔒 not checked.

The engine is free: never re-inspect by hand what a checkpoint judged. Bulk work → a cheaper model when the harness allows
(one worker per concern to remediate, one to research a missing profile, one to fill the survey); hand each the concern's
report file and rows, take back "done / not done + why". Your context: the README, the plan, the decisions.

## 5. Start, reabsorb

- **Start:** audit the empty repo; approve config proposals, then the full bare plan (§2); `blueprint apply --approve DIGEST`; fill every `{{name}}` from the repo, then the profile. Never
  add CI (ADR 0027).
- **Reabsorb:** a blueprint gap, or anything no checkpoint covers → one bead in the **shelf**, `blueprint lacks: <what>`
  (repo, evidence, the checkpoint you'd add). Never change blueprint from the consumer.
- **A stack or role with no standard** is the shelf's gap: say "no standard for this stack yet", propose research as a
  decision (default yes). On the yes, one worker drafts a `status = "provisional"` profile into
  `docs/blueprint/proposals/`; the bead names the draft.

## 6. Survey and relay (end of every run)

Read the engine's `python/blueprint/src/blueprint/survey.toml` in a shelf checkout, or from the installed package with
`uv run python -c 'from importlib.resources import files; print(files("blueprint").joinpath("survey.toml").read_text())'`
(add `--project <engine folder>` to `uv run` when using the shelf clone). Copy its questions to `docs/blueprint/survey.md`, one table per section (`id | question | answer | evidence`),
answered from the closed set, one line of evidence each. As a critic: "yes" without evidence = "partly".

**No run ends without the relay.** `blueprint relay --repo . --bead ID=TITLE … --friction KIND=TEXT …` prints the block;
end your last message with it, or send it to the shelf's session when the harness can. Class each friction honestly
(`engine-defect`, `template-ergonomics`, `harness`, `agent-mistake`); never file your own mistake as the engine's.

## Gotchas

- Never let bd install its own hooks (`bd init --skip-hooks`; never `bd hooks install`).
- Set beads up from the main checkout, never a linked worktree: `bd init` there writes `.beads` into the main checkout and auto-commits
  editor files (`[settings] beads = true` refuses in a worktree). A worktree reads the main one through `BEADS_DIR`.
- First push of a new repo: add the remote and push the code with `BD_DOLT_PUSH_OPTIONAL=1 git push -u origin main` (the `bd sync` hook
  has no Dolt remote yet and blocks a plain push), then `bd dolt push`. Leave `sync.remote` unset while git's origin carries it
  (`backlog.no-duplicate-remote`).
- A node folder below depth 3, or Python in a folder with no root manifest, is declared: `[[module]] path = "<folder>" stack = "node"` (or `"python"`; those are the only module stacks) in `.config/blueprint.toml`. A node module whose committed build must not go stale adds `build = "<folder from the repo root>"`: the gate then renders `build-check` (rebuild into a temp folder, diff) and no hand-written recipe or `gate.recipe-shadowing` override is needed.
- A repo that ships an artifact (a client zip, a folder) declares it: `[[release]] artifact = "dist/pack.zip"`, `build = "just build"`, optional `deny = [...]` and `allow = [...]` in `.config/blueprint.toml`. `release.content` then fails on dev tooling in it (tests, `build*.py`, `.git*`, `__pycache__`, `.env`) or a declared `deny`; an unbuilt artifact is 🔒, never a pass.
- `--audit` adds audit-only rows (slow, or reading this clone's state); the repo's `just blueprint` skips them.
- Decision records, glossary: not blueprint's → `python -m any_knowledge`. Agent docs: `blueprint gate render`.
- A repo with no code yet declares its stack (`[profile] stacks = ["python-uv"]` in `.config/blueprint.toml`). Never
  invent rows for what the engine does not check.
- On request ("audit how agents build and test here"): judge against [agentic-delivery.md](agentic-delivery.md) by evidence,
  row by row; its ❌ rows → beads.
