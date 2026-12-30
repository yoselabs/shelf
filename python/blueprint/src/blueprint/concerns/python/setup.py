from __future__ import annotations

import json
import tomllib
from typing import TYPE_CHECKING

from blueprint import config, floor_pins, install_process, toml_spans, upgrade_steps
from blueprint.concerns.python import starter
from blueprint.model import toml_table
from blueprint.profile import load_state
from blueprint.tools.ruff import FILES as RUFF_FILES

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


INITIAL_TOOLS = ("uv", "shellcheck", "gitleaks")
PINS = {"uv": "0.13.13", "shellcheck": "0.12.0", "gitleaks": "8.30.1", "prek": "0.6.1", "bd": "1.3.4"}
_TABLES = {
    "tool.pytest.ini_options": ('addopts = "--strict-markers"\nfilterwarnings = ["error"]\ntimeout = 900\ntestpaths = ["tests"]\n'),
    "tool.codespell": "check-hidden = true\n",
    "tool.coverage.run": 'source = ["src"]\ndata_file = ".cache/coverage"\n',
    "tool.blueprint.test": 'coverage = "pytest-cov"\nfloor = 65\n',
    "tool.blueprint.test.units.suite": 'paths = ["tests"]\n',
}


def manifest(text: str) -> str:
    data = tomllib.loads(text)
    for name, body in _TABLES.items():
        parts = name.split(".")
        if parts[-1] not in toml_table(data, *parts[:-1]):
            spans = toml_spans.Spans(text)
            inline = any(text[start] == "{" for width in range(1, len(parts)) for start, _ in spans.ranges.get(tuple(parts[:width]), []))
            if inline:
                for key, value in tomllib.loads(body).items():
                    text = toml_spans.add(text, (*parts, key), json.dumps(value))
            else:
                text += f"\n[{name}]\n{body}"
    tomllib.loads(text)
    return text


def files(repo: Path, changes: dict[str, str]) -> dict[str, str]:
    name = "pyproject.toml"
    if not (repo / name).is_file():
        return changes
    changes[name] = manifest(changes.get(name, (repo / name).read_text()))
    data = tomllib.loads(changes[name])
    if "cache-dir" not in toml_table(data, "tool", "ruff") and not any((repo / p).is_file() for p in RUFF_FILES[:2]):
        changes[name] = toml_spans.add(changes[name], ("tool", "ruff", "cache-dir"), '".cache/ruff"')
    mise = next((repo / p for p in (".config/mise.toml", "mise.toml") if (repo / p).is_file()), None)
    pins = toml_table(tomllib.loads(mise.read_text()), "tools") if mise else {}
    version = pins.get("uv")
    if isinstance(version, str) and "required-version" not in toml_table(data, "tool", "uv") and not (repo / "uv.toml").is_file():
        changes[name] = toml_spans.add(changes[name], ("tool", "uv", "required-version"), f'">={version}"')
    if not load_state(repo).modules:
        path = repo / config.STATE_FILE
        before = path.read_text() if path.is_file() else ""
        changes[config.STATE_FILE] = before.rstrip() + '\n\n[[module]]\npath = "."\nstack = "python"\n'
    path = repo / ".gitignore"
    before = path.read_text() if path.is_file() else ""
    missing = [p for p in (".cache/", ".claude/worktrees/", ".worktrees/") if p not in before.splitlines()]
    if missing:
        changes[".gitignore"] = before + ("\n" if before and not before.endswith("\n") else "") + "\n".join(missing) + "\n"
    return starter.files(repo, changes)


def install(repo: Path, env: Mapping[str, str]) -> None:
    upgrade_steps.run_process(
        ("mise", "install", "--locked"),
        cwd=repo,
        env={
            **env,
            "MISE_IGNORED_CONFIG_PATHS": env["HOME"] + "/.config/mise",
            "MISE_SYSTEM_CONFIG_FILE": "/nonexistent/mise/config.toml",
        },
    )


def environment(repo: Path, env: Mapping[str, str]) -> Mapping[str, str]:
    if not (repo / "pyproject.toml").is_file() or not (repo / ".config/mise.toml").is_file():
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
    activated["PATH"] = str(repo / ".venv/bin") + ":" + activated["PATH"]
    return activated


def step(name: str) -> str:
    if name.endswith("pyproject.toml"):
        return f"dev dependencies in {name}"
    return f"create starter file {name}" if name.startswith("src/") else f"create {name}"


def pin(tool: str, version: str) -> str:
    if tool == "prek":
        return f'"github:j178/prek" = {{ version = "{version}", bin = "prek" }}'
    return floor_pins.line(tool, version)
