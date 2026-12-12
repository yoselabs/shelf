# any-shell-policy

Stop hand-rolling shell-text guards. `Command` holds parsed arguments, assignments, redirects and
heredoc input; `ShellText` separates executable substitutions from quoted data; `ReadOnlyCheck`
classifies known writes, unknown programs and known reading forms. Stdlib only, with no execution or I/O.

Default view: `read_only_check(text).kind` is `fatal`, `unclassified` or `ok`; `.detail` explains a
finding and `.words` holds distinct unknown program names. A known write takes precedence over unknowns.

Opt-ins: `parse` exposes commands, `shell_text` exposes operators and substitution bodies,
`Command.path_arguments` projects candidate path operands, `git_write` detects recognized Git changes,
and `judge` runs application rules in order, stopping at the first block.

```python
from any_shell_policy import parse, read_only_check

assert read_only_check('echo "$(cat README.md)"').kind == "ok"
assert read_only_check('echo "$(rm file)"').kind == "fatal"
assert read_only_check("python3 -V").words == ("python3",)
commands = parse("rg -g '*.py' needle src")
assert commands is not None
assert commands[0].path_arguments == ("src",)
```

| input | behavior |
|---|---|
| `a \| b && c ; d`, newline, `(a)` | separate commands |
| `echo 'x;y' "a>b"` | quoted separators and comparisons stay data |
| `$(...)`, backticks, including inside double quotes | recursive classification; literal single-quoted text stays data |
| `sudo env A=1 nohup cmd` | `Command.words` unwraps launchers; `.name` strips the program path |
| `sh -c`, `bash -lc`, `eval`, shell heredoc/here-string input | replaced by the script's commands, depth limited to 3 |
| assignments, loops, conditionals, functions, nested case arms, bare globs | grammar removed, executable bodies inspected |
| `cmd >out 2>>log`, `> /dev/null`, `2>&1` | file redirects retained; quiet ones dropped |
| `cat <<EOF ... EOF` | body retained as `Command.stdin`, treated as data |
| `sed`, `find`, `sort`, `rg`, `jq`, `git` | known execution/write options refused; sed admits only inline print scripts |

`parse(text) -> list[Command] | None` flattens outer commands followed by executable substitutions.
Substitution output is unknown: its source is removed from outer argument values, never evaluated.
`shell_text(text) -> ShellText | None` retains quoting and heredoc data in `.text`, replaces immediate
substitutions with empty text, and omits quoted/heredoc data from `.exposed`. `.substitutions` contains
the original immediate bodies, including their nested source. `.writes` detects exposed output redirects
and process substitutions. `has_write_syntax` also flags executable substitutions and malformed input.

`strip_excluded(argv)` removes exclusion operands while retaining positive glob selectors.
`Command.path_arguments` drops search expressions and printed text, and includes redirect targets.
It is a heuristic projection, with no path expansion or filesystem resolution. The app owns path policy.

Wrapper writes remain visible: `time -o FILE` (including attached/clustered short options) and
`--output=FILE` contribute output targets. `nohup` is conservatively a potential `nohup.out` write,
since terminal attachment is unknown. Plain `time` and `time -p` remain reads. Wrapper operands for
`env -C`, `sudo`/`doas` select directories or read configuration; `xargs -a` reads input.
`sudo -e` / `--edit` instead writes its file operands and is classified as a write.
`nice`, `ionice`, `timeout`, `setsid` and `stdbuf` have no file-writing options in the wrapper table.

`git_write(text)` returns a short description of the first recognized ref/index/worktree-changing
Git command, or `None`. Unknown Git subcommands and malformed shell are outside that narrow detector;
`None` is not authorization. Use `read_only_check` for read-only decisions, and keep actor permissions local.

`judge(rules, tool, tool_input)` returns `Verdict(blocked, reason)`. Rules return a verdict, a nonempty
reason to block, or `None`/`""` to allow. Exceptions propagate.

This is an accident filter, not a security boundary. Reader flags and launchers are heuristics, not an
exhaustive shell implementation. It does not evaluate variables, aliases, globs, previously defined
functions, shell pipelines feeding scripts, or arbitrary programs. Heredoc bodies are data even with
unquoted delimiters, so shell expansion there is outside the contract. `$'...'`, arithmetic expansion,
unclosed regions and excessive nesting fail closed. Pre-execution callers should reject both non-ok
classifications and `None` from parsing. After-execution callers decide whether to record or stop.

Public: `Command`, `ReadOnlyCheck`, `ShellText`, `Rule`, `Verdict`, `parse`, `shell_text`,
`read_only_check`, `git_write`, `has_write_syntax`, `strip_excluded`, `judge`.
Submodule helpers are unstable. See CHANGELOG.md before upgrading.
