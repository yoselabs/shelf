# verb-cli

**Stop hand-writing argparse for a function that already says what it takes.** A
pydantic-annotated signature becomes CLI flags, and the parsed flags become its keyword
arguments.

```python
from typing import Annotated
from pydantic import Field
import verb_cli as vc

async def read(type_: Annotated[str, Field(alias="type", description="the kind")], id_: Annotated[str, Field(alias="id")],
               *, dry_run: bool = False, frontmatter: dict | None = None, limit: int = 8) -> ...: ...

specs = vc.flags_of(read)            # [FlagSpec(dest='type_', flag='--type', ...), ...]
vc.to_argparse(parser, specs)        # --type --id --dry-run/--no-dry-run --frontmatter --limit
kwargs = vc.kwargs_of(parser.parse_args(argv), specs)
await read(**kwargs)
```

## Rules

- One flag per parameter; `self`, `*args` and `**kwargs` are skipped. `dest` is the
  parameter's own name, so the function is called by its real signature.
- The flag is `Annotated[..., Field(alias=...)]`'s alias when present, else the parameter
  name, `_` → `-` (`type_` → `--type`). `Field(description=...)` is the help; without one the help is a type label (`text`,
  `integer`, `number`, `path`, `true or false`, `JSON object`, `JSON array`, `JSON value`).
- `T | None` is `T`. Required is "has no default".
- `bool` → a paired `--flag/--no-flag`. `int`, `float`, `Path` are converted; `str` and
  any other scalar stay text.
- Anything else — `list`, `dict`, a `Literal`, a model — is **one JSON flag**. Left out, it
  is left out of the call, so the function's own default applies (a default is never decoded
  as JSON). Given, it is decoded; a type with `model_validate` (a pydantic model) is
  validated. Invalid JSON raises `FlagJsonError` (a `VerbCliError`) naming the flag.

Metadata is read by duck typing (`alias`, `description`, `model_validate`): stdlib only,
pydantic optional.

## Shared flags, repeats, positionals, leniency (0.5)

- `GroupedCli(verbs, shared=Cls)`: the parameters of `Cls` are flags of every verb, accepted before or after the command; the
  verb gets one built instance. `parser(description=, epilog=)` set the root text; a group's text comes from `descriptions=`.
- `list[str | int | float | Path]` is a repeatable flag (`--tag a --tag b`); JSON is still accepted.
- `Annotated[list[T], POSITIONAL]` is a variadic positional (`find a b`).
- `Annotated[list[T], MANY]` is a flag that takes every word after it (`review --cards a b`, argparse `nargs="+"`) and may repeat;
  as in argparse, a positional after it is read as one more word (`--cards a b d`: `d` is a card).
- `Lenient`: `parse(argv, lenient=...)` forgives an agent's spelling: a bare string for a union-with-str JSON flag,
  `name=value`, `flag=false`, `--x a,b`. Off by default.
- `%` in a description or `Field(description=...)` is escaped; `--help` no longer crashes.

## Testing the --help tree

`verb_cli.testing.assert_help_tree(parser)` walks `--help` on the parser and every subcommand
(exit 0, a description between usage and arguments, no option or positional without help, every
subcommand listed with text). A subparser added with `help=None` is left out of argparse's listing,
so give `add_parser` both `help=` and `description=` (ADR 0025). Stdlib only.

## Verbs: subcommands, positionals, choices, shared parameters (0.2)

```python
from dataclasses import dataclass
from typing import Annotated, Literal
import verb_cli as vc

@dataclass(frozen=True)
class Target:
    repo: str = "."
    kb: str | None = None

def show(target: Target, address: Annotated[str, vc.POSITIONAL], *, mode: Literal["short", "full"] = "short"):
    """Show one thing."""

cli = vc.VerbCli({"show": show}, shared=Target)
parser = cli.parser(prog="ogy")      # ogy show ADDRESS [--mode {short,full}] [--repo R] [--kb K]
cli.parse(argv).call()               # Invocation(name, fn, args, kwargs, shared)
cli.specs("show")                    # the verb's own FlagSpecs, for another surface (MCP)
```

- `Annotated[T, POSITIONAL]` is a positional argument; with a default it is optional (`nargs="?"`);
  on `*args` it is `nargs="*"`. Positional-only parameters are called by position.
- `choice_flags_of(fn)` maps `Literal[...]` and an `Enum` of one value type (by value) to argparse
  `choices`; `flags_of(fn)` keeps a Literal as one JSON flag. `VerbCli` uses `choice_flags_of`.
- `shared` is a class whose signature names the shared parameters (dataclass or model); they become flags on
  every verb, and a verb parameter annotated with that class receives the built instance. A clash raises
  `VerbCliError`. The subparser help is the docstring's first line.
