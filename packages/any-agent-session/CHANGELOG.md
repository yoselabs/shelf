# any-agent-session — changelog

AI-facing only: one line per contract-shape change, arrow notation.

## Unreleased

- 0.1.1: session titles use `any_printable.one_line` for terminal/control cleaning; local colon replacement, 60-character cap and ellipsis policy unchanged.

- 0.1.0: new `current(env, *, home, user, host, cwd=None) -> Session(agent, id, title, where, problem)`; `agent` is `"codex"` (`CODEX_THREAD_ID`, name from `session_index.jsonl`), `"claude"` (`CLAUDE_CODE_SESSION_ID`, last `custom-title` else `ai-title` of the transcript), `"ci"` (`CI` truthy) or `"manual"`; `Session.label()` one line; titles one line, no `:`, at most 60 characters; never raises
