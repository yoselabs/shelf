<!-- rendered by `blueprint gate render` sha256=347997e84bca8fa4: never edit -->
# Agent briefs

Template for briefing an in-session coding agent (a helper that edits the repo). The coordinator copies it, fills `<…>`, sends it.
Form of the text: [writing-for-agents.md](writing-for-agents.md). Legwork helpers that only read → goal, files, "do not commit" suffice.

## Brief

```
Goal: <one sentence> (bead <id>; `bd show <id>`, never create, close or comment beads).
Rules: root cause, generic, nothing temporary. Never `--no-verify`. No bare `git stash`. No push, no PR.
First command: git fetch origin main -q; git checkout -q -b <branch> origin/main
Read: AGENTS.md, <the docs/agents files by trigger>, <the files that hold the change>.
Scenario first: write the failing scenario or test, run it, quote its red output in the hand-back. Then the code.
Scope: <files and behaviours>. Nothing else: no unrequested feature, key, row, allowlist entry, release or refactor.
Rules that bit: <the repo's arch rules that apply, from the list below>.
Verify: <the recipes below>. Do NOT run `just check`.
Commit locally, message ends with the attribution line; report in <N> words.
```

## Rules that bit (python-uv; other stacks: the same, from their stack file)

- No `bool` parameter with a default → an enum or two functions.
- 400 SLOC per file, 140 columns. A big file = a missing boundary: split by concept, never trim.
- A private helper name is unique per package.
- Tool paths via `shutil.which`; no literal `/usr/bin/...`. Hash tables and algorithms via `hashlib` constants.
- A new public name used nowhere → delete it. A generated file is never hand-edited → run the render recipe.

## Verification that avoids the gate

| what | command |
|---|---|
| tests the change touches | the repo's `just test` (inner loop in [python.md](python.md)) |
| lint, format, size, names, scans | `just preflight` (about a minute) |
| rendered files in step | `just render` |
| the change's own scenario | run it red first, then green: both outputs in the hand-back |

Never the tools raw (`uv run ruff`, `pytest`): a raw call skips the gate's receipts.

## Hand-back

- Branch, commit sha, files touched.
- Red-first output quoted, then the green run. "Untested" and "not done" stated.
- Each scope item: done | not done. Anything added outside scope: listed, or removed.
- The recipes run, with their results.

## Coordinator: merging agent branches

A hand-back is a claim, not evidence → read the diff.

1. `git diff origin/main...<branch>`: every hunk inside the scope list; red-first output present; no unrequested addition → send back.
2. One branch at a time: `git merge --no-commit <branch>`; resolve; do not commit yet.
3. `just preflight` on the merged tree; red → fix or send back before the next branch.
4. Commit the merge. Next branch, repeat from 2.
5. After the last merge: `just check` once, bare. One run per tree ([gate.md](gate.md)).
6. Push, merge or release only on the owner's yes ([working-with-agents.md](working-with-agents.md)).
7. A brief or hand-back that missed a rule here → fix this file, never the next brief alone.
