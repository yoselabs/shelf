<!-- rendered by `blueprint gate render` sha256=e8efa85fb66fd819: never edit -->
# Writing for agents

Applies to every text an agent reads: AGENTS.md, `docs/agents/`, a skill, a prompt, a brief for a helper. Each token is paid on
every read. Model line:

> Gate: `just check`, bare (no `|`, `>`). Run before `git push`; the hook then skips. Slow → background. Red → read its log, don't re-run. Never run parts alone.

## Form

- Command first, then rules as fragments: `Slow → background`, `no \`|\``. No connective prose.
- Structure over sentences: a list for rules, a table for rows with the same fields, `a → b → c` for a sequence.
- Symbols an agent already reads: `→`, `|`, `>`, `≥`, `✅`/`❌`. No invented abbreviations.
- One term per concept, everywhere; existing words over coinages.

## Content

- Rules, not reasons. Keep a reason only when an agent would argue the rule away without it, in one clause.
- No history, dates, incidents or measurements → ADRs. A rule needs no story to be followed.
- Add only what the agent would get wrong without it; never what `ls`, `grep` or `--help` answers.
- Stack-neutral unless the file is per stack (`just check`, never `uv run just check`).
- A default, not a menu: one way per job, with its escape hatch.
- Shape output with a positive recipe (what to write), not a prohibition. Prohibitions only for concrete tokens or hard gates
  ("never `--no-verify`").

## Changing a text

- Shorten without losing a rule: list the old file's rules, check each is in the new one.
- Keep every literal an agent or a test matches on (commands, flags, paths, template placeholders (`{{…}}`), quoted grants).
- Read by trigger: a file states when to read it; an index lists it with that trigger, never its contents.
