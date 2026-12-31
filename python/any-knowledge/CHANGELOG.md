# any-knowledge — changelog

AI-facing only: one line per contract-shape change, arrow notation.

## 0.14.0

- Define whole-rerun external CPU load, a twice-limit ceiling under overload, and measured CPU times and limits in every completed CPU nonjudgment summary in the testing rule template.

## 0.13.0

- Require green `just preflight`, including architecture checks, before every branch handover; helpers forbidden to run it report the reason and leave acceptance to the coordinator's green run.

- Define quiet-machine CPU reruns and overloaded nonjudgment without suite, coverage, release or gate pass receipts in the testing rule template.
- Distinguish completed CPU-only nonjudgment from unfinished overloaded tests: rerun the latter alone once, then refuse the gate without selective failure retry if still unfinished; never retry a finished assertion failure.

## 0.12.0

## 0.11.0

- Align generated agent docs on release-only full checks, helper authority and isolation, render repairs, and declared workflow exceptions.
- Allow repo-specific decision stores and root commands; name test commands through the stack file.

## 0.8.0

- Agent testing template → every reached test runs together, with no slow or long tier; suite selection and the single CPU limit remain.

- Document the single call-phase CPU limit, one isolated rerun and failure without a receipt; markers cannot raise the limit.

- Agent templates → test paths relative to the Python project; preflight after the first implementation file and before reporting.

## 0.5.0

- Agent gate template → start once, background when slow, wait for the completion notice and never poll the log.

- agent template gate.md: preflight quick steps → now include types
- agent templates: comments and docstrings banned unless a program reads them, the gate table sends an inline suppression to `[[approval]]`; a tool directive is bare, its reason in `[[approval]]` (was: comments say why; an inline suppression carries its reason)

- `agents/agent-briefs.md` template (shelf-81y4.22): the brief for an in-session coding agent and the coordinator checklist for merging its branch; a row in `agents-md-block.md`, an entry in `agent-docs.toml`.
- 0.4.0: `check --docs FOLDER` (every file under FOLDER has one row in FOLDER/INDEX.md with a class built/design/evidence; `docs_index.problems`); `check --glossary` accepts docs/glossary.md and fails a malformed term table or a term defined twice (`glossary.problems`); verb `extract [--budget N] [--priority TERM]` and `glossary.extract` (terms within a byte budget); `term_table.cells/tables` (pipe-in-code-span-safe). Nothing removed.

- `agents/gate.md` template: a `Code folders are modules` section with a worked `[[module]]` and `[[snippet]]` (shelf-zxig).
- `agents/gate.md` template: shell recipes are `[script]` (no shebang, no `set -euo pipefail`), a fixed-word parameter carries `[arg(pattern=...)]` (shelf-geh3).

## 0.3.2

- `agents/gate.md` template: a Never-bypass row forbids piping `just check` through `tail`/`head`/`grep`; `agents-md-block.md`: a line under Done says run the gate bare, read the printed log path, never re-run to see more

## 0.3.1

- `agents/mcp.md` template: the surface-integrity row asks for `verbs` (four hints required) and a `verbs.lint` test (shelf-siac)

## 0.3.0

- `agents/working-with-agents.md` template, delivery scope (shelf-9cv0): the example grant names tickets `a2-101..103`, branch `feature/a2-epic`, and excludes merge/deploy/data changes; a narrower grant or a later "go ahead" is never broadened; handoff phases and the no-bypass rule stay. Tested.

## 0.2.0

- `agents/testing.md` template: the slow-test section says what `docs/agents/testing.md` says (a second `-m slow` pass for a suite whose key changed), no longer "the per-commit run leaves it out" (shelf-q40b).

- 0.1.0: moved out of blueprint: `adr` (FOLDER, files, parse, problems, index), `templates` (`Selection`, required, block, render, install), `checks` (glossary, adr_format, adr_index -> list[str]); verbs `index [--write]`, `check [--glossary]`, `seed`.
