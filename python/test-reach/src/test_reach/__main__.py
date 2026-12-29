from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from test_reach.impact import measure, render
from test_reach.record import drift, load, record, save

if TYPE_CHECKING:
    from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="test_reach")
    sub = parser.add_subparsers(dest="command", required=True)
    impact = sub.add_parser("impact", help="measure a package and group tests that go or change with a source feature")
    impact.add_argument("root", type=Path, help="package directory containing src/ and tests/")
    impact.add_argument("target", help="package-relative source path, optionally followed by ::qualified.function")
    rec = sub.add_parser("record", help="measure the test files and write the reach map")
    rec.add_argument("--out", type=Path, required=True)
    cmp_ = sub.add_parser("drift", help="measure the test files and flag reach that grew past a baseline map")
    cmp_.add_argument("--baseline", type=Path, required=True)
    cmp_.add_argument("--threshold", type=int, default=0, help="flag a test file that gained more than this many source files")
    for each in (rec, cmp_):
        each.add_argument("root", type=Path)
        each.add_argument("test_files", nargs="+", help="repo-relative test files")
        each.add_argument("--import-root", action="append", dest="import_roots", default=None)
    args = parser.parse_args(argv)
    if args.command == "impact":
        try:
            report = measure(args.root, args.target)
        except ValueError as exc:
            parser.error(str(exc))
        sys.stdout.write(render(report))
        return 1 if report.failed else 0
    roots = tuple(args.import_roots or ("src",))
    measured = record(args.root, args.test_files, import_roots=roots)
    if args.command == "record":
        save(args.out, measured)
        return 0
    flagged = drift(load(args.baseline), measured, threshold=args.threshold)
    for item in flagged:
        added = ", +".join(item.added)
        sys.stdout.write(f"{item.test_file}: {item.before} -> {item.after} source files (+{added})\n")
    return 1 if flagged else 0


if __name__ == "__main__":
    raise SystemExit(main())
