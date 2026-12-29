"""`python -m any_knowledge`: `index [--write]` and `check`, each over `--repo` (default: the current directory).

`index` prints docs/adr/INDEX.md as the ADRs generate it, or writes it. `check` exits 1 on a malformed ADR or a stale index, and with
`--glossary` on a missing glossary, a malformed term table or a term defined twice, and with `--docs FOLDER` on an INDEX.md that
does not list every file once; `extract` prints the glossary terms that fit `--budget` bytes; a repo with no docs/adr/ is not judged.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from any_knowledge import adr, checks, glossary

if TYPE_CHECKING:
    from collections.abc import Sequence


def _index(args: argparse.Namespace) -> int:
    text = adr.index(args.repo.resolve())
    if args.write:
        (args.repo / adr.FOLDER / adr.INDEX).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


def _check(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    found = [*checks.adr_format(repo), *checks.adr_index(repo), *(checks.glossary(repo) if args.glossary else [])]
    for folder in args.docs:
        found += checks.docs_inventory(repo, folder)
    for line in found:
        sys.stderr.write(f"{line}\n")
    if found:
        sys.stderr.write(f"format: {checks.FORMAT}; index: {checks.REGENERATE}\n")
    return 1 if found else 0


def _extract(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    file = glossary.path(repo)
    if file is None:
        sys.stderr.write("no CONTEXT.md or docs/glossary.md\n")
        return 1
    try:
        sys.stdout.write(glossary.extract(file.read_text(encoding="utf-8"), budget=args.budget, priority=tuple(args.priority)))
    except ValueError as error:
        sys.stderr.write(f"{file.relative_to(repo)}: {error}\n")
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="any_knowledge", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, fn, text in (
        ("index", _index, "print docs/adr/INDEX.md as the ADRs generate it"),
        ("check", _check, "fail on a malformed ADR or a stale index"),
        ("extract", _extract, "print the glossary terms that fit a byte budget"),
    ):
        sp = sub.add_parser(name, help=text, description=text)
        sp.add_argument("--repo", type=Path, default=Path())
        sp.set_defaults(run=fn)
        if name == "index":
            sp.add_argument("--write", action="store_true", help="write docs/adr/INDEX.md instead of printing")
        if name == "check":
            sp.add_argument("--glossary", action="store_true", help="also require CONTEXT.md or docs/glossary.md, with sound term tables")
            sp.add_argument(
                "--docs", action="append", default=[], metavar="FOLDER", help="also check FOLDER/INDEX.md lists every file once"
            )
        if name == "extract":
            sp.add_argument("--budget", type=int, default=glossary.DEFAULT_BUDGET, help="byte budget of the output")
            sp.add_argument("--priority", action="append", default=[], metavar="TERM", help="a term to list first (repeatable, in order)")
    args = parser.parse_args(argv)
    return int(args.run(args))
