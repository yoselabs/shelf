# Shell conventions

Stack: shell (sh and bash scripts). Gate: `just check`.

## Tools per role

| role | tool | configured in |
|---|---|---|
| formatter | shfmt `-d` | `.editorconfig` `[*.sh]` |
| linter | shellcheck at its default severity (never `-S error`: it misses unquoted expansions) | inline `# shellcheck disable=SCnnnn` with a reason |
| strict mode | every executable script: `set -euo pipefail` (bash) or `set -eu` (/bin/sh) | the script's header |
| tests | none proven; candidate: bats-core | - |
| hooks | prek: shellcheck and shfmt on staged scripts | [gate.md](gate.md) |

Both tools pinned in `.config/mise.toml`.

## Rules

- `set -euo pipefail` on the line after the shebang. No comments but `shellcheck` directives.
- A script that must run on after a failure (a probe, a report) keeps `-u` and `pipefail`:
  `blueprint exception add override stack.shell.strict-mode --scope <script-path> --reason "<why>" --expires YYYY-MM-DD`
  (or `--adr <decision>`). Ask the owner in chat; record only their actual words with `blueprint exception yes <id> --said "<their words>"`.
- Quote every expansion: `"$var"`, `"$@"`; `rm -rf "${dir:?}"/*` (an empty variable → `rm -rf /*`).
- A library meant to be sourced: not executable (mode 644), sets no modes.
- `#!/usr/bin/env bash` for bash; bash 4+ features only if the header says so (macOS ships 3.2).
- Past one screen of logic → move to the repo's main language.
- Each shellcheck disable: inline, on the line, with why. Never file-wide.

## Run

```bash
just check                              # the gate
shfmt -w $(git ls-files '*.sh')         # format in place
```
