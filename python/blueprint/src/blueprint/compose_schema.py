from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import stream_proc

from blueprint import compose_model


def check(repo: Path, files: list[str], *, command: list[str], conftest: str = "conftest") -> int:
    failed = False
    for bundle in compose_model.bundles(compose_model.parse(repo, files, conftest)):
        argv = [
            *command,
            "--env-file",
            "/dev/null",
            *(word for path in bundle.paths for word in ("-f", path)),
            "config",
            "--no-interpolate",
            "--no-env-resolution",
            "-q",
        ]
        done = stream_proc.completed(argv, cwd=repo, check=False, timeout=30)
        failed |= done.returncode != 0
    return int(failed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate Compose schemas with main files and additions, without loading environment files."
    )
    parser.add_argument("files", nargs="*")
    args = parser.parse_args(argv)
    command = ["docker-compose"] if shutil.which("docker-compose") else ["docker", "compose"]
    return check(Path.cwd(), args.files or compose_model.files(), command=command)


if __name__ == "__main__":
    sys.exit(main())
