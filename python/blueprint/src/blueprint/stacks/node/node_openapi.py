from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

import stream_proc

from blueprint import approvals, protected
from blueprint.stacks.node.part_scope import configured_parts, parts_from

TIMEOUT = 120.0


def _script(package: str) -> bool:
    scripts = json.loads(package).get("scripts", {})
    return isinstance(scripts, dict) and isinstance(scripts.get("openapi"), str) and bool(scripts["openapi"].strip())


def _at_base(repo: Path, base: str, path: str) -> str | None:
    done = subprocess.run(["git", "show", f"{base}:./{path}"], cwd=repo, capture_output=True, text=True, check=False, timeout=TIMEOUT)
    return done.stdout if done.returncode == 0 else None


def enrolled(root: Path) -> bool:
    package = root / "package.json"
    return (root / "openapi.json").is_file() and package.is_file() and _script(package.read_text(encoding="utf-8"))


def _folders_at_base(repo: Path, base: str) -> set[str]:
    done = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "-z", base], cwd=repo, capture_output=True, text=True, check=False, timeout=TIMEOUT
    )
    if done.returncode:
        message = f"cannot list OpenAPI parts at {base}"
        raise ValueError(message)
    names = tuple(name for name in done.stdout.split("\0") if name)
    available = set(names)
    texts: dict[str, str | None] = {}

    def read(path: str) -> str | None:
        if path not in texts:
            texts[path] = _at_base(repo, base, path) if path in available else None
        return texts[path]

    return {part.folder for part in parts_from(names, read)}


def removals(repo: Path) -> int:
    base = protected.widest_base_of(repo)
    if not base:
        return 0
    granted = approvals.granted(repo, approvals.local_today())
    bad = 0
    folders = {part.folder for part in configured_parts(repo)} | _folders_at_base(repo, base)
    for folder in sorted(folders):
        artifact = (Path(folder) / "openapi.json").as_posix()
        if enrolled(repo / folder) or granted.get(("node.openapi-removal", artifact), 0) > 0:
            continue
        previous = _at_base(repo, base, (Path(folder) / "package.json").as_posix())
        if previous and _script(previous) and _at_base(repo, base, (Path(folder) / "openapi.json").as_posix()) is not None:
            command = _openapi_command(folder)
            request = shlex.join(
                [
                    "blueprint",
                    "exception",
                    "add",
                    "approval",
                    "node.openapi-removal",
                    "--file",
                    artifact,
                    "--reason",
                    "retiring this API",
                ]
            )
            sys.stderr.write(
                f"openapi: {folder}: restore openapi.json and its openapi script; regenerate with `{command}`; "
                f"or request removal approval: `{request}`. {approvals.ASK}\n"
            )
            bad = 1
    return bad


def _openapi_command(folder: str) -> str:
    return shlex.join(["pnpm", *(["--dir", folder] if folder != "." else []), "run", "openapi"])


def _regenerate(root: Path, command: str) -> int:
    artifact = root / "openapi.json"
    before = artifact.read_bytes()
    mode = artifact.stat().st_mode
    try:
        done = stream_proc.completed(["pnpm", "run", "openapi"], cwd=root, check=False, timeout=TIMEOUT)
        if done.returncode:
            sys.stderr.write(f"openapi: {artifact}: script failed ({done.returncode}); run `{command}`\n")
            return 1
        if not artifact.is_file() or artifact.read_bytes() != before:
            sys.stderr.write(f"openapi: {artifact}: stale openapi.json; run `{command}`\n")
            return 1
    except (OSError, subprocess.TimeoutExpired) as exc:
        sys.stderr.write(f"openapi: {artifact}: generator failed: {exc}; run `{command}`\n")
        return 1
    finally:
        artifact.write_bytes(before)
        artifact.chmod(mode)
    return 0


def check(repo: Path, folder: Path) -> int:
    if not enrolled(folder):
        return 0
    return _regenerate(folder, _openapi_command(folder.relative_to(repo).as_posix()))
