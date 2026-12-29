# Shell command parsing, classification and rule running

Status: **candidate**. Shape is flexible; no consumer protection claimed.

The public surface and limitations are specified in [README.md](README.md).
`parse` retains arguments, assignments, non-quiet redirects and heredoc data, recursively looking
through shell scripts and executable substitutions to depth 3. Outer commands precede substitution
commands. Quoted separators and comparison operators remain data. Function/case/glob grammar is
consumed without becoming unknown command names. Malformed or unsupported regions return `None`.

`read_only_check` returns a frozen `ReadOnlyCheck`: known writes or malformed/unsupported syntax
are `fatal`; unknown programs are `unclassified`, deduplicated in `.words`; known readers are `ok`.
Fatal findings override unknown programs. Executable substitutions use the same classifier recursively.
`shell_text` returns a frozen `ShellText` with transformed source, exposed operators and immediate
substitution source. `has_write_syntax` flags exposed writes, substitutions and malformed syntax.

`Command.path_arguments` projects candidate path operands, removing search expressions, printed
data and exclusions. Positive selectors remain. `git_write` detects recognized changing Git forms;
its absence is not proof of safety. Apps own credential rules, actor permissions, process ownership,
and pre-execution versus after-execution enforcement. No consumer imports, third-party dependencies,
filesystem reads, expansion or command execution.

`judge` is first-block-wins; rule exceptions propagate. These APIs are accident filters, not isolation.

Executable acceptance: `tests/test_read_only.py` with all 138 donor corpus commands and independently
captured classifications, `tests/test_regions.py`, `tests/test_parse.py`, `tests/test_command.py`,
`tests/test_judge.py`, `tests/test_property_parse.py`, `tests/test_boundary_any_shell_policy.py`.
