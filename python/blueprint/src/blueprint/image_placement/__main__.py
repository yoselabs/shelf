from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from blueprint.errors import BlueprintError
from blueprint.image_placement import context


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Resolve the build context of a repository Dockerfile", allow_abbrev=False)
    parser.add_argument("dockerfile")
    args = parser.parse_args(argv)
    try:
        resolved = context(Path.cwd(), args.dockerfile)
    except (OSError, ValueError, subprocess.SubprocessError, BlueprintError) as error:
        parser.error(str(error))
    sys.stdout.write(resolved + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
