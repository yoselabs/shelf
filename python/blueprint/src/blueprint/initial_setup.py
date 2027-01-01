from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint import install_process, stack_seam

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


PINS = {
    "shellcheck": "0.12.0",
    "gitleaks": "8.30.1",
    "prek": "0.6.1",
    "bd": "1.3.4",
    "just": "1.59.0",
    "rg": "16.0.0",
    "ast-grep": "0.51.3",
}
_AGENTS = """# Working agreement

Gate: `just check`, bare. Tests: `just test`. Never bypass hooks or suppress findings.
Code: `src/`. Tests: `tests/`. Architecture: {architecture}.
Write a failing scenario before implementation. Preserve the coverage floor.
Track work in bd; keep task auto-push enabled. A repo without origin keeps tasks local until its owner adds one.
Code commits and pushes require the owner's explicit approval.
"""
_JUSTFILE = (
    'set shell := ["bash", "-euo", "pipefail", "-c"]\n'
    'export PATH := justfile_directory() / "{venv}/bin" + ":" + `MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" '
    "MISE_SYSTEM_CONFIG_FILE=/nonexistent/mise/config.toml MISE_EXEC_AUTO_INSTALL=false mise exec -- printenv PATH`\n"
)


def files(repo: Path, changes: dict[str, str], architecture: str, venv: str) -> dict[str, str]:
    if not (repo / "AGENTS.md").exists():
        changes["AGENTS.md"] = _AGENTS.format(architecture=architecture)
    if not any((repo / name).exists() for name in ("justfile", ".justfile", "Justfile")):
        changes["justfile"] = _JUSTFILE.format(venv=venv)
    return changes


def environment(repo: Path, env: Mapping[str, str]) -> Mapping[str, str]:
    if not (repo / ".config/mise.toml").is_file():
        return env
    done = install_process.capture(
        ("mise", "env", "--json"),
        cwd=repo,
        env={**env, "MISE_IGNORED_CONFIG_PATHS": env["HOME"] + "/.config/mise", "MISE_SYSTEM_CONFIG_FILE": "/nonexistent/mise/config.toml"},
    )
    if done.returncode:
        message = f"cannot activate installed tools: {done.stderr}"
        raise ValueError(message)
    activated = {**env, **json.loads(done.stdout.strip() or "{}")}
    venv = next(
        (s.setup_venv for s in stack_seam.LAYOUTS.values() if s.setup_venv and (repo / s.container_manifest).is_file()),
        ".config/checks/.venv",
    )
    activated["PATH"] = str(repo / venv / "bin") + ":" + activated["PATH"]
    return activated


def pin(tool: str, version: str) -> str | None:
    if tool == "prek":
        return f'"github:j178/prek" = {{ version = "{version}", bin = "prek" }}'
    return None


def pins() -> dict[str, str]:
    return PINS | {tool: version for s in stack_seam.LAYOUTS.values() for tool, version in s.setup_pins.items()}
