"""`test-lineage rank ROOT` and `test-lineage change ROOT [--base REF] [--head REF]` and `test-lineage gate ROOT`."""

from __future__ import annotations

import sys
from collections.abc import Sequence  # noqa: TC003
from pathlib import Path  # noqa: TC003  verb-cli reads the flag types from the signature at run time
from typing import Annotated

from verb_cli import POSITIONAL, VerbCli

from .change import Report, change_report
from .rank import rank as rank_functions
from .render import render_change, render_rank


def _packages(package: str | None) -> list[str] | None:
    return package.split(",") if package else None


def rank(root: Annotated[Path, POSITIONAL], *, package: str | None = None, src: str = "src", tests: str = "tests", top: int = 50) -> int:
    """Print the functions most aimed at by unit tests, as a Markdown table."""
    sys.stdout.write(render_rank(rank_functions(root.resolve(), tests, src, _packages(package)), top))
    return 0


def _report(root: Path, *, base: str | None, head: str | None, package: str | None, src: str, tests: str) -> Report:
    return change_report(root.resolve(), base=base, head=head, src=src, tests=tests, packages=_packages(package))


def change(
    root: Annotated[Path, POSITIONAL],
    *,
    base: str | None = None,
    head: str | None = None,
    package: str | None = None,
    src: str = "src",
    tests: str = "tests",
) -> int:
    """Print every function changed against a base: shape before and after, tests aimed. Reports, exits 0."""
    sys.stdout.write(render_change(_report(root, base=base, head=head, package=package, src=src, tests=tests)))
    return 0


def gate(
    root: Annotated[Path, POSITIONAL],
    *,
    base: str | None = None,
    head: str | None = None,
    package: str | None = None,
    src: str = "src",
    tests: str = "tests",
) -> int:
    """Print only the flagged rows (cc or fan-out grown past its cap); exit 1 when there is one."""
    rep = _report(root, base=base, head=head, package=package, src=src, tests=tests)
    sys.stdout.write(render_change(Report(rep.base, rep.n_files, [r for r in rep.rows if r.gate])))
    return 1 if rep.n_gate else 0


_DOCS = {
    "rank": "Print the functions most aimed at by unit tests, as a Markdown table.",
    "change": "Print every function changed against a base: shape before and after, tests aimed. Reports, exits 0.",
    "gate": "Print only the flagged rows (cc or fan-out grown past its cap); exit 1 when there is one.",
}


def build_cli() -> VerbCli:
    return VerbCli({"rank": rank, "change": change, "gate": gate}, docs=_DOCS)


def main(argv: Sequence[str] | None = None) -> int:
    return build_cli().parse(argv, prog="test-lineage").exit_code()


def run() -> None:
    sys.exit(main())
