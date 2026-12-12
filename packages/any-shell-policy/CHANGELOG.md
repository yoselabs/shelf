# any-shell-policy — changelog

- 0.2.2: retain `time -o` / `--output` writes through nested wrappers and shell scripts in read-only classification, write detection and path operands; classify `nohup` as a potential `nohup.out` write and `sudo -e` / `--edit` operands as writes. Plain `time` and `time -p` remain reads.

- 0.2.1: `parse` consumes timing prefixes (`time`, `time -p`, `time --`) before grouped commands; `read_only_check` reports the enclosed programs and writes, preserving quoted reserved words as command names after grammar prefixes
- 0.2.0: new `read_only_check(text) -> ReadOnlyCheck(kind, detail, words)` (`fatal` / `unclassified` / `ok`); recursively classifies executable substitutions with reader option/script checks; no role or process-ownership policy
- 0.2.0: new `shell_text(text) -> ShellText(text, exposed, substitutions) | None`, `.writes`; `git_write(text) -> str | None`; `Command.path_arguments` excludes search expressions, printed text and exclusion operands
- 0.2.0: `parse` sees substitutions inside double quotes and consumes function/case/glob grammar; outer commands precede substitution commands, with substitution text removed from argument values; nesting beyond 3 fails closed
- 0.2.0: `has_write_syntax` becomes quote-aware, malformed input fails closed; heredoc data remains inert; arithmetic expansion is unsupported
