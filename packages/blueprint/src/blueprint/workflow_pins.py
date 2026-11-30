"""Every `uses:` in a GitHub workflow is pinned to what cannot move: a full commit SHA, or an image digest.

Run by the rendered `workflows` step as `python -I -m blueprint.workflow_pins [--repo R]`, beside actionlint. A tag (`@v4`) or a branch
(`@main`) is a pointer its owner can repoint, so a workflow that runs it runs code nobody reviewed (the 2025 tj-actions/changed-files
compromise moved every tag). Allowed: `owner/repo[/path]@<40 hex>`, a local path (`./...`, in this repo), and
`docker://image@sha256:<64 hex>`.
A line scan, not a YAML parse: `uses:` is one scalar on one line. Exit 1 with one `path:line message` per unpinned reference. Stdlib only.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

FOLDER = ".github/workflows"
_USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(?P<value>.*?)\s*$")
_SHA = re.compile(r"@[0-9a-f]{40}$")
_DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")


def workflow_files(repo: Path) -> list[Path]:
    """The repo's workflow files, sorted."""
    folder = repo / FOLDER
    return sorted(p for p in folder.glob("*.y*ml") if p.suffix in {".yml", ".yaml"} and p.is_file()) if folder.is_dir() else []


def _scalar(raw: str) -> str:
    """The scalar without a trailing ` # comment` and its quotes."""
    raw = re.sub(r"\s+#.*$", "", raw) if not raw.startswith(("'", '"')) else raw
    return raw.strip().strip("'\"")


def _pinned(value: str) -> bool:
    if value.startswith("./"):
        return True  # this repo's own action: it moves with the workflow that names it
    return bool((_DIGEST if value.startswith("docker://") else _SHA).search(value))


def problems(repo: Path) -> list[str]:
    """`path:line message` for each `uses:` of a workflow that is not pinned."""
    out: list[str] = []
    for path in workflow_files(repo):
        rel = path.relative_to(repo).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")  # lossy-ok: detect: only `uses:` lines are searched
        for number, line in enumerate(text.splitlines(), start=1):
            if (found := _USES.match(line)) and not _pinned(value := _scalar(found["value"])):
                out.append(
                    f"{rel}:{number} `uses: {value}` is not pinned: use a full commit SHA (`@<40 hex>`, the tag in a comment) or a digest"
                )
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    bad = problems(args.repo)
    for line in bad:
        sys.stderr.write(f"workflow-pins: {line}\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
