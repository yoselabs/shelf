# verb-cli — changelog

AI-facing only: one line per contract-shape change (old ⇒ new).

- 0.4.0: new  ⇒  `GroupedCli({name: (group | None, fn)})`: `<group> <verb>` over one `VerbCli` per group, `.names()`, `.parser()`, `.parse()`, `.groups`, `.flat`; a leading `<group>_` is stripped from a verb's name inside its group, a collision raises `VerbCliError`; help is three short levels (root: each group with its verb names, group: each verb with its required flags, verb: its flags)
- 0.3.0: breaking  ⇒  `flags_of(fn, *, choices=False)` loses `choices`; new `choice_flags_of(fn)` (the old `choices=True`: a `Literal` or `Enum` of one value type is argparse choices); `flags_of(fn)` is the old default (one JSON flag); `VerbCli` uses `choice_flags_of`, as before
