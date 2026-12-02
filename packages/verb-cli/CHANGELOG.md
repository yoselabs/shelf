# verb-cli — changelog

AI-facing only: one line per contract-shape change (old ⇒ new).

- 0.5.0: new  ⇒  `GroupedCli(shared=cls, descriptions=)`: shared flags are accepted before or after the command and hoisted into one instance; `parser(description=, epilog=)`; `list[str|int|float|Path]` is a repeatable flag (JSON still accepted); `Annotated[list[T], POSITIONAL]` is a variadic positional (`nargs="*"`); intermixed parsing; `%` in help text escaped; `help_text` exported; `Lenient` and `parse(lenient=)`, `invocation(lenient=)`: a bare string for a union-with-str JSON flag, `name=value`, `flag=false`, `--x a,b`
- 0.4.0: new  ⇒  `GroupedCli({name: (group | None, fn)})`: `<group> <verb>` over one `VerbCli` per group, `.names()`, `.parser()`, `.parse()`, `.groups`, `.flat`; a leading `<group>_` is stripped from a verb's name inside its group, a collision raises `VerbCliError`; help is three short levels (root: each group with its verb names, group: each verb with its required flags, verb: its flags)
- 0.3.0: breaking  ⇒  `flags_of(fn, *, choices=False)` loses `choices`; new `choice_flags_of(fn)` (the old `choices=True`: a `Literal` or `Enum` of one value type is argparse choices); `flags_of(fn)` is the old default (one JSON flag); `VerbCli` uses `choice_flags_of`, as before
