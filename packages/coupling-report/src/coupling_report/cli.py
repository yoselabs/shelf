"""`coupling-report report ROOT... [--package A,B] [--tests DIR] [--out DIR]`, `report-json ROOT...` and `catalog`."""

from __future__ import annotations

import json
import sys
from pathlib import Path  # noqa: TC003  verb-cli reads the flag types from the signature at run time
from typing import TYPE_CHECKING, Annotated

from verb_cli import POSITIONAL, VerbCli

from .catalog import ANTIPATTERNS
from .render import render_markdown
from .report import build_report

if TYPE_CHECKING:
    from collections.abc import Sequence

    from .model import Report

JSON_NAME = "structure-report.json"
MARKDOWN_NAME = "structure-report.md"


def _dump(data: object) -> str:
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _built(roots: tuple[Path, ...], package: str | None, tests: Path | None) -> Report:
    return build_report([r.resolve() for r in roots], package.split(",") if package else None, [tests] if tests else None)


def _write(built: Report, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / JSON_NAME).write_text(_dump(built), encoding="utf-8")
    (out / MARKDOWN_NAME).write_text(render_markdown(built), encoding="utf-8")


def report(*roots: Annotated[Path, POSITIONAL], package: str | None = None, tests: Path | None = None, out: Path | None = None) -> int:
    """Print the Markdown summary of the packages under the package roots; with --out, write both files instead (read-only on the code)."""
    built = _built(roots, package, tests)
    if out is not None:
        _write(built, out)
    else:
        sys.stdout.write(render_markdown(built))
    return 0


def report_json(*roots: Annotated[Path, POSITIONAL], package: str | None = None, tests: Path | None = None) -> int:
    """Print the full JSON report of the packages under the package roots."""
    sys.stdout.write(_dump(_built(roots, package, tests)))
    return 0


def catalog() -> int:
    """Print the anti-pattern catalog (id, detector, threshold, remedy, seen_in) as JSON."""
    sys.stdout.write(_dump(list(ANTIPATTERNS)))
    return 0


_DOCS = {
    "report": (
        "Print the Markdown summary of the packages under the package roots; with --out, write both files instead (read-only on the code)."
    ),
    "report-json": "Print the full JSON report of the packages under the package roots.",
    "catalog": "Print the anti-pattern catalog (id, detector, threshold, remedy, seen_in) as JSON.",
}


def build_cli() -> VerbCli:
    return VerbCli({"report": report, "report-json": report_json, "catalog": catalog}, docs=_DOCS)


def main(argv: Sequence[str] | None = None) -> int:
    return build_cli().parse(argv, prog="coupling-report").exit_code()


def run() -> None:
    sys.exit(main())
