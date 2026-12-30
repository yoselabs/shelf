from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.changelog import changelog

if TYPE_CHECKING:
    from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect changes/*.md into a package's release changelog; remove collected files.")
    parser.add_argument("package", type=Path, help="package directory")
    parser.add_argument("version", help="release X.Y.Z")
    args = parser.parse_args(argv)
    try:
        changelog.collect(args.package, args.version)
    except (OSError, ValueError) as error:
        parser.exit(1, f"changelog: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
