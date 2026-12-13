<!-- rendered by `blueprint gate render` sha256=f236befc0b256252: never edit -->
# Editing many files

Read before changing more than three sites at once. Every bulk edit gets a check.

- 1-3 known sites: Edit. Never `sed -i`.
- One pattern, many sites: preview `ast-grep run -l <lang> -p '<old>' -r '<new>' <dir>` (diff only, writes nothing). Apply:
  the same command + `-U`, as its own call.
- Per-site values or logic: a script file, not a heredoc. Parse with the language's syntax tree, hold the expected count per
  file, assert it, exit 1 on a mismatch. Dry run by default, `--write` applies. Never print `MISS` and continue.
- Reads and counts: `rg -uu` (includes ignored and hidden files). `--count-matches` counts; exit 1 = no match.
- Then, each its own call, no `&&` or `;` chains: `just format`, `git diff --stat`, `just check`.
- Show the owner `git diff`, never the script.
