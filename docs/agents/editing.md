<!-- rendered by `blueprint gate render`: never edit -->
# Editing many files

Read before changing more than three sites at once. The edit engine matters little; what failed in practice was an edit with no check: a regex that clipped an argument list, a `MISS` printed while the run still succeeded, a syntax error found only on the first real run, and the owner reviewing a script instead of a diff.

- 1-3 known sites: Edit. Never `sed -i`.
- One pattern, many sites: preview with `ast-grep run -l <lang> -p '<old>' -r '<new>' <dir>` (prints a diff, writes nothing). Apply with the same command plus `-U`, as its own call.
- A value differs per site, or logic is needed: write a script file, not a heredoc. Parse with the language's own syntax tree, hold the expected count per file, assert it, exit 1 on a mismatch. Dry run by default, `--write` to apply. Never print `MISS` and continue.
- Reads and counts: `rg -uu` (`-uu` includes ignored and hidden files, so nothing is skipped silently). `--count-matches` counts matches; exit 1 means no match.
- Then, each as its own call, no `&&` or `;` chains: `just format`, `git diff --stat`, `just check`.
- Show the owner `git diff`, never the script.
