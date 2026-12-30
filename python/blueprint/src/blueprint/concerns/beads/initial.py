from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import apply as row_apply
from blueprint import install_process, runner
from blueprint.concerns.beads.backlog import STRICT

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def _initialize_command(argv: list[str], repo: Path, env: Mapping[str, str]) -> str | None:
    done = install_process.capture(argv, cwd=repo, env=env)
    return done.stderr if done.returncode else None


def write(repo: Path, env: Mapping[str, str], steps: list[str]) -> list[str]:
    return _initial_tracker(repo, env) if any(s.startswith("initialize the local task tracker") for s in steps) else []


def _initial_tracker(repo: Path, env: Mapping[str, str]) -> list[str]:
    planned = {row.id for row in runner.run(repo, env=dict(env)).rows if row.verdict.is_bad}
    failed = _initialize_command(
        ["mise", "exec", "--", "bd", "init", "--skip-hooks", "--skip-agents", "--non-interactive"], repo, {**env, "BD_NO_GIT_OPS": "true"}
    )
    if failed is not None:
        message = f"task tracker initialization failed: {failed}"
        raise ValueError(message)
    path = repo / ".beads/config.yaml"
    try:
        path.read_text()
    except FileNotFoundError:
        return []
    lines = [f"{key}: {value}" for key, value in STRICT.items() if "." not in key]
    groups = sorted({key.split(".")[0] for key in STRICT if "." in key})
    for group in groups:
        lines.append(f"{group}:")
        for key, value in STRICT.items():
            if key.startswith(group + "."):
                nested = key.removeprefix(group + ".").split(".")
                lines.extend("  " * (i + 1) + part + ":" for i, part in enumerate(nested[:-1]))
                lines.append("  " * len(nested) + nested[-1] + f": {value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for _ in range(2):
        rows = [row for row in runner.run(repo, env=dict(env)).rows if row.id not in planned]
        row_apply.write_files(repo, env, rows)
    return [".beads/ (local tracker; auto-push enabled for an owner-provided origin)"]
