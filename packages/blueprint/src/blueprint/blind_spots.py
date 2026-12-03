"""The blind-spot map: every tracked Python file is one the type checker and the linter both report on.

A gate is only as wide as the files it reads. A `project-excludes` glob that is too wide, a `# pyrefly: ignore-errors` or `# ruff: noqa`
header, a per-file ignore of a whole rule, a folder the config never includes: each makes a file the gate passes without looking at it
(shelf beads j4qq and 66d2: the type gate skipped 312 production files, unseen). A test cannot see that; a planted defect can.

How: copy every tracked `*.py` (and the ruff, pyrefly and pyproject configs, wherever they sit) into a temp folder, append one defect each
(`_CANARY_TYPE: int = 'planted'` for the type checker, an unused import for ruff), run pyrefly and ruff once each, and list the files
neither (or one of them) reported. The repo itself is never written to, so a parallel gate step or an editor never sees a planted line.
The ruff run gets the file list explicitly with `--force-exclude`, as the gate does, so an `exclude` is judged and not bypassed.

`.config/blind-spots/allow.toml` lists the files that are blind on purpose, each with its one-line reason (and optionally `until`):

    [allow]
    "packages/a/bench/run_*.py" = "optional engines, never installed in the shared venv"

A key is a path or an fnmatch pattern (`*` crosses `/`). An entry with no reason, one that ran out, or one matching no blind file fails
too, so the list never outlives the need. Needs the repo's own `pyrefly` and `ruff` installed beside the interpreter (the rendered step
runs it as `uv run python -I -m blueprint.blind_spots`).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
from datetime import date
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

from blueprint.exemption import lapsed, reason_of
from blueprint.model import python_folder
from blueprint.stdlib_shadow import tracked_python

ALLOW_FILE = ".config/blind-spots/allow.toml"  # the consumer's own list, relative to --repo
PLANT = "\n_CANARY_TYPE: int = 'planted'\n\nimport json as _canary_unused_import\n"
CONFIG_NAMES = ("pyproject.toml", "pyrefly.toml", "ruff.toml", ".ruff.toml")
TIMEOUT = 1800.0  # seconds one tool may take
CHUNK = 1500  # file arguments per ruff call (argument-length limit)
CHECKERS = ("pyrefly", "ruff")


def tracked_configs(repo: Path) -> list[str]:
    """Repo-relative config files of the checkers, wherever they sit (ruff and pyrefly read the nearest one)."""
    done = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=repo, capture_output=True, text=True, check=True, timeout=60.0,
    )  # fmt: skip
    return sorted(p for p in done.stdout.split("\0") if p and Path(p).name in CONFIG_NAMES and (repo / p).is_file())


def plant(repo: Path, into: Path, files: Sequence[str]) -> None:
    """A copy of the files and configs under `into`, each Python file with both planted defects appended."""
    for rel in tracked_configs(repo):
        (into / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo / rel, into / rel)
    for rel in files:
        target = into / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        text = (repo / rel).read_bytes()
        target.write_bytes(text + (b"" if text.endswith(b"\n") or not text else b"\n") + PLANT.encode())


def _spawn(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False, timeout=TIMEOUT)


def _tool(name: str) -> list[str]:
    """The checker as this interpreter's module: the rendered step runs under `uv run`, so it is the repo's own pinned one."""
    return [sys.executable, "-m", name]


def _posix_in(root: Path, folder: Path, path: str) -> str:
    absolute = Path(path) if Path(path).is_absolute() else folder / path
    return absolute.resolve().relative_to(root.resolve()).as_posix()


def reported_by_pyrefly(root: Path, folder: Path) -> set[str]:
    """Files (relative to `root`) a pyrefly run over the planted copy reports the planted assignment in."""
    done = _spawn([*_tool("pyrefly"), "check", "--output-format", "json"], folder)
    start = done.stdout.find("{")
    try:
        errors: list[dict[str, Any]] = json.loads(done.stdout[start:])["errors"] if start >= 0 else []
    except (json.JSONDecodeError, KeyError) as exc:
        msg = f"pyrefly gave no readable report (exit {done.returncode}): {(done.stdout + done.stderr).strip()[-300:]}"
        raise RuntimeError(msg) from exc
    if done.returncode not in (0, 1):
        msg = f"pyrefly failed (exit {done.returncode}): {done.stderr.strip()[-300:]}"
        raise RuntimeError(msg)
    return {_posix_in(root, folder, str(e["path"])) for e in errors if e.get("name") == "bad-assignment"}


def reported_by_ruff(root: Path, folder: Path, files: Sequence[str]) -> set[str]:
    """Files an explicit, `--force-exclude` ruff run over the planted copy reports the planted unused import in."""
    seen: set[str] = set()
    names = [str((root / f).relative_to(folder)) for f in files if (root / f).is_relative_to(folder)]
    for i in range(0, len(names), CHUNK):
        cmd = [*_tool("ruff"), "check", "--force-exclude", "--select", "F401", "--no-fix", "--output-format", "json", *names[i : i + CHUNK]]
        done = _spawn(cmd, folder)
        if done.returncode not in (0, 1):
            msg = f"ruff failed (exit {done.returncode}): {done.stderr.strip()[-300:]}"
            raise RuntimeError(msg)
        seen |= {_posix_in(root, folder, str(e["filename"])) for e in json.loads(done.stdout or "[]")}
    return seen


def blind(repo: Path) -> dict[str, list[str]]:
    """{file: the checkers that did not report the planted defect} for every tracked Python file."""
    files = tracked_python(repo)
    if not files:
        return {}
    sub = python_folder(repo) or "."
    with tempfile.TemporaryDirectory(prefix="blind-spots-") as tmp:
        root = Path(tmp)
        plant(repo, root, files)
        folder = root / sub
        seen = {"pyrefly": reported_by_pyrefly(root, folder), "ruff": reported_by_ruff(root, folder, files)}
    out: dict[str, list[str]] = {}
    for rel in files:
        missed = [c for c in CHECKERS if rel not in seen[c]]
        if missed:
            out[rel] = missed
    return out


def problems(found: dict[str, list[str]], allow: dict[str, object], today: date) -> list[str]:
    """The lines to print: blind files not allowed, entries with no reason, entries matching no blind file, and entries that ran out."""
    out = [
        f"{path}: {' and '.join(missed)} report nothing planted in it (the gate passes this file unread; "
        f"fix the exclusion or allow it in {ALLOW_FILE} with a reason)"
        for path, missed in found.items()
        if not any(fnmatchcase(path, pattern) for pattern in allow)
    ]
    for path, entry in sorted(allow.items()):
        reason = reason_of(entry)
        if not reason.strip():
            out.append(f"{ALLOW_FILE}: {path} has no reason; every entry needs a one-line reason")
        elif not any(fnmatchcase(blind_path, path) for blind_path in found):
            out.append(f"{ALLOW_FILE}: {path} is no longer blind; delete its entry ({reason})")
        elif (late := lapsed(entry, today)) is not None:
            out.append(f"{ALLOW_FILE}: {path} {late}; close the blind spot, or extend `until` with the reason it still stands")
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--allow", type=Path, help=f"the allowlist (default: {ALLOW_FILE} under --repo)")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today(), help="the date the entries are judged on")  # noqa: DTZ011
    args = parser.parse_args(argv)
    allow_file = args.allow or args.repo / ALLOW_FILE
    allow = tomllib.loads(allow_file.read_text(encoding="utf-8")).get("allow", {}) if allow_file.is_file() else {}
    try:
        found = blind(args.repo)
    except (RuntimeError, subprocess.SubprocessError, OSError) as exc:
        sys.stderr.write(f"blind-spots: could not run ({exc}) -- not a pass\n")
        return 2
    bad = problems(found, allow, args.today)
    for line in bad:
        sys.stderr.write(f"blind-spots: {line}\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
