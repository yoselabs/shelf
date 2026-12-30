from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import gate_graph, hook_config
from blueprint.model import Finding, Sub, check_each, failing, not_applicable, not_checked, passing
from blueprint.names import canonical_name
from blueprint.tools import uv as uv_files

if TYPE_CHECKING:
    from blueprint.model import Context, Profile

_ID = "stack.python-uv.uv-tool"
_STATEMENT = "an application installed as a uv tool has the dependency versions uv.lock pins"
_INSTALL_RECIPES = ("install", "reinstall", "tool-install", "install-tool")


def _applies(profile: Profile) -> bool:
    return profile.kind == "application" and "python-uv" in profile.stacks


_APPLIES_WHEN = "The repo is an application on the python-uv stack"


def _reinstall_step(ctx: Context) -> str | None:
    gate = gate_graph.load(ctx)
    if gate is not None:
        for name in _INSTALL_RECIPES:
            if name in gate.recipes and "uv tool install" in gate.recipes[name].body:
                return f"just {name}"
    return f"the post-merge hook in {hook_config.locate(ctx.repo)}" if "uv tool install" in (hook_config.read(ctx) or "") else None


def _single(finding: Finding) -> list[Sub]:
    return [Sub("stack/python-uv", _ID, _STATEMENT, finding)]


@check_each(_ID, _STATEMENT, audit_only=True, applies=_applies, applies_when=_APPLIES_WHEN, layer="stack")
def uv_tool(ctx: Context) -> list[Sub]:
    project = ctx.toml(ctx.py("pyproject.toml")).get("project")
    meta = project if isinstance(project, dict) else {}
    name = str(meta.get("name", ""))
    if not meta.get("scripts") or not name:
        return _single(not_applicable("no [project.scripts] entry point: nothing is installed as a uv tool"))
    tool_dir = ctx.run("uv", "tool", "dir", timeout=30)
    if tool_dir is None or tool_dir.returncode != 0:
        return _single(not_checked("`uv tool dir` did not answer: uv is not installed"))
    env = next((d for d in (Path(tool_dir.stdout.strip()) / n for n in (name, canonical_name(name))) if d.is_dir()), None)
    if env is None:
        return _single(not_applicable(f"{name} is not installed as a uv tool on this machine"))
    listed = ctx.run("uv", "pip", "list", "--python", str(env / "bin" / "python"), "--format", "json", timeout=60)
    installed: dict[str, str] = {}
    try:
        installed = {canonical_name(str(p["name"])): str(p["version"]) for p in json.loads(listed.stdout)} if listed else installed
    except (json.JSONDecodeError, KeyError, TypeError):
        installed = {}
    if not installed:
        return _single(not_checked(f"could not list the packages of the {name} tool environment"))
    return _compare_tool(ctx, name, installed)


def _compare_tool(ctx: Context, name: str, installed: dict[str, str]) -> list[Sub]:
    lock = ctx.py(uv_files.LOCK)
    raw = ctx.toml(lock).get("package")
    if not isinstance(raw, list) or not raw:
        return _single(not_checked(f"{lock} has no locked packages to compare with the {name} tool environment"))
    packages: list[object] = raw
    locked = {canonical_name(str(p["name"])): str(p["version"]) for p in packages if isinstance(p, dict) and "name" in p and "version" in p}
    drift = [
        f"{n} {v} (lock {locked[n]})" for n, v in sorted(installed.items()) if n in locked and n != canonical_name(name) and locked[n] != v
    ]
    if not drift:
        return _single(passing(f"the {name} tool environment matches uv.lock ({len(installed)} packages)"))
    step = _reinstall_step(ctx)
    folder = shlex.quote(ctx.py_folder())
    reinstall = (
        "constraints=$(mktemp) && "
        f"uv export --project {folder} --locked --no-dev --no-emit-project --format requirements.txt "
        '--output-file "$constraints" && '
        f'uv tool install --reinstall --editable {folder} --constraints "$constraints"'
    )
    exact = f"reinstall from {lock}: `{reinstall}`"
    fix = (
        f"{exact}; update {step} to run this after every lock change"
        if step
        else f"{exact}; add a `just install` recipe running it and a post-merge hook that calls it, so a lock change reinstalls"
    )
    return _single(
        failing(
            f"the installed {name} tool differs from uv.lock: {', '.join(drift)}; `just check` uses .venv and cannot see it",
            fix,
        )
    )
