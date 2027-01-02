from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

import child_env
import stream_proc

from blueprint import code_files, gate_graph, hook_config, stack_manifests, versions
from blueprint.concerns.stacks.profile_data import load_profiles
from blueprint.model import FixedBy, check, failing, not_applicable, not_set_up, passing, toml_table, uses_beads
from blueprint.stacks.node import gate_js
from blueprint.stacks.node.tools import biome as biome_tool
from blueprint.stacks.node.tools import floor_tsc
from blueprint.tools import mise as mise_tool

if TYPE_CHECKING:
    from collections.abc import Mapping

    from blueprint.model import Context, Finding

_MISE, _LOCK = mise_tool.CONFIG, mise_tool.LOCK


def installed_version(tool: str, env: Mapping[str, str], repo: Path) -> str | None:
    argv = ("gitleaks", "version") if tool == "gitleaks" else VERSION_ARGV.get(tool)
    if argv is None:
        return None
    try:
        executable = child_env.find(argv[0], env).path
    except child_env.NotFound:
        return None
    asked = {**env, **mise_tool.NO_AUTO_INSTALL}
    done = stream_proc.completed_text((str(executable), *argv[1:]), cwd=repo, env=asked, capture_output=True, check=False, timeout=30)
    return versions.printed_release(done.stdout) if done.returncode == 0 else None


_PYTHON_EXACT = re.compile(
    r"v?(?:[0-9]+!)?[0-9]+(?:\.[0-9]+)*"
    r"(?:[-_.]?(?:alpha|beta|preview|pre|a|b|rc|c)[-_.]?[0-9]*)?"
    r"(?:-[0-9]+|[-_.]?(?:post|rev|r)[-_.]?[0-9]*)?"
    r"(?:[-_.]?dev[-_.]?[0-9]*)?"
    r"(?:\+[a-z0-9]+(?:[-_.][a-z0-9]+)*)?",
    re.IGNORECASE | re.ASCII,
)
_NUMBERS = re.compile(r"[0-9]+(?:\.[0-9]+)*")
_FLOOR = re.compile(r">=\s*([0-9]+(?:\.[0-9]+)*)")
_ALIASES = {"beads": "bd", "ripgrep": "rg"}
VERSION_ARGV = {
    "uv": ("uv", "--version"),
    "just": ("just", "--version"),
    "prek": ("prek", "--version"),
    "bd": ("bd", "--version"),
    "rg": ("rg", "--version"),
    "ast-grep": ("ast-grep", "--version"),
    "git-lfs": ("git", "lfs", "version"),
    "godot": ("godot", "--version"),
    "git": ("git", "--version"),
    "node": ("node", "--version"),
    "shellcheck": ("shellcheck", "--version"),
    biome_tool.NAME: (biome_tool.NAME, "--version"),
    floor_tsc.PACKAGE: (floor_tsc.NAME, "--version"),
    "actionlint": ("actionlint", "--version"),
    "hadolint": ("hadolint", "--version"),
    "conftest": ("conftest", "--version"),
}
_TOOLS = Path(__file__).resolve().parent.parent.parent / "tools.toml"
_INSTALL = (
    'a recipe (`just tools`) that runs `MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" '
    "MISE_SYSTEM_CONFIG_FILE=/nonexistent/mise/config.toml mise install --locked`"
)


def _rust_just(ctx: Context) -> bool:
    manifest = stack_manifests.recipe_project_manifest(ctx.repo)
    groups = toml_table(ctx.toml(manifest), "dependency-groups")
    return any(isinstance(deps, list) and any(str(d).startswith("rust-just") for d in deps) for deps in groups.values())


def _loose_script_tools(ctx: Context, known: dict[str, str]) -> dict[str, str]:
    loose = gate_js.loose(ctx.repo, ctx.listing()) or []
    out = {biome_tool.NAME: "loose JavaScript (the gate's `js-lint` step)"} if loose else {}
    if gate_js.untyped(ctx.repo, loose):
        out[floor_tsc.PACKAGE] = "loose TypeScript (the gate's `js-lint` step)"
    return {name: why for name, why in out.items() if name not in known}


def needed(ctx: Context) -> dict[str, str]:
    needed: dict[str, str] = {}
    profiles = load_profiles()
    for stack in ctx.profile.stacks:
        if profile := profiles.get(stack):
            needed.update(profile.pins)
    if ctx.profile.stacks:
        needed["rg"] = "agent search and counts"
        needed["ast-grep"] = "agent bulk edits"
    if code_files.listed(ctx.repo, code_files.SHELL, ctx.listing()):
        needed.setdefault("shellcheck", "a tracked shell file (the gate's `scripts` step)")
    needed.update(_loose_script_tools(ctx, needed))
    if hook_config.read(ctx) is not None:
        needed["prek"] = hook_config.locate(ctx.repo)
    if uses_beads(ctx.profile):
        needed["bd"] = ".beads/"
    if ctx.read("justfile") is not None and not _rust_just(ctx):
        needed["just"] = "justfile"
    if any(name == "godot" for name, _ in ctx.profile.frameworks):
        needed["godot"] = "project.godot"
    return needed


def agent_clis() -> dict[str, str]:
    rows = tomllib.loads(_TOOLS.read_text(encoding="utf-8")).get("agent-cli", [])
    return {str(name): str(row["why"]) for row in rows for name in row["names"]}


def floored() -> frozenset[str]:
    return frozenset(tomllib.loads(_TOOLS.read_text(encoding="utf-8")).get("floor", {}).get("tools", []))


def two_component() -> frozenset[str]:
    return frozenset(tomllib.loads(_TOOLS.read_text(encoding="utf-8")).get("two-component", {}).get("tools", []))


def platform_independent() -> frozenset[str]:
    return frozenset(tomllib.loads(_TOOLS.read_text(encoding="utf-8")).get("platform-independent", {}).get("backends", []))


def exact_version(key: str, version: str) -> bool:
    if key.startswith(("pipx:", "uv:")):
        return _PYTHON_EXACT.fullmatch(version) is not None
    if re.split(r"[:/]", key)[-1] in two_component() and versions.is_two_part(version):
        return True
    return versions.is_release(version)


def tool_name(key: str, spec: object) -> str:
    named = (spec.get("rename_exe") or spec.get("bin")) if isinstance(spec, dict) else None
    tail = re.split(r"[:/]", key)[-1]
    return str(named) if named else _ALIASES.get(tail, tail)


def _version(spec: object) -> str:
    return str(spec.get("version", "")) if isinstance(spec, dict) else str(spec)


def _numbers(text: str) -> tuple[int, ...]:
    found = _NUMBERS.search(text)
    return tuple(int(n) for n in found.group().split(".")) if found else ()


def _pins(ctx: Context) -> dict[str, tuple[str, str]]:
    return {tool_name(key, spec): (key, _version(spec)) for key, spec in toml_table(ctx.toml(_MISE), "tools").items()}


def _locked(ctx: Context) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for key, entries in toml_table(ctx.toml(_LOCK), "tools").items():
        rows = entries if isinstance(entries, list) else [entries]
        found[key] = {str(e.get("version", "")) for e in rows if isinstance(e, dict)}
    return found


def _os_restricted(spec: object) -> bool:
    return isinstance(spec, dict) and bool(spec.get("os"))


def _lock_command(ctx: Context) -> str:
    kept = ctx.path(".config/mise/locks")
    if kept.is_dir() and any(p.is_file() for p in sorted(kept.rglob("*"))):
        return "`mise lock`, then restore what it removed with `git checkout -- .config/mise/locks`"
    return "`mise lock`"


def _lock_platform_gaps(ctx: Context) -> list[str]:
    pins = toml_table(ctx.toml(_MISE), "tools")
    held: dict[str, set[str]] = {}
    settled: dict[str, set[str]] = {}
    independent = platform_independent()
    for key, entries in toml_table(ctx.toml(_LOCK), "tools").items():
        rows = [e for e in (entries if isinstance(entries, list) else [entries]) if isinstance(e, dict)]
        backends = {key.partition(":")[0]} | {str(e.get("backend", "")).partition(":")[0] for e in rows}
        if backends & independent:
            continue
        held[key] = {name.removeprefix("platforms.") for e in rows for name in e if name.startswith("platforms.")}
        settled[key] = {str(p) for e in rows if isinstance(e.get("unsupported_platforms"), list) for p in e["unsupported_platforms"]}
    everywhere = {key: got for key, got in held.items() if not _os_restricted(pins.get(key))}
    declared = set().union(*everywhere.values())
    fix = _lock_command(ctx)
    return [
        f"{key} is locked for no {', '.join(sorted(declared - got - settled[key]))} (run {fix})"
        for key, got in sorted(everywhere.items())
        if key in pins and declared - got - settled[key]
    ]


def _godot_sdk(ctx: Context) -> str | None:
    for _, root in ctx.profile.frameworks:
        for csproj in sorted(ctx.path(root).glob("*.csproj")):
            if found := re.search(
                r"Godot\.NET\.Sdk/(\d+\.\d+\.\d+)", csproj.read_text(encoding="utf-8", errors="replace")
            ):  # lossy-ok: parse
                return found.group(1)
    return None


def _cross_file(ctx: Context, pins: dict[str, tuple[str, str]]) -> list[str]:
    problems: list[str] = []
    if "just" in pins and _rust_just(ctx):
        problems.append("just is pinned twice: in mise.toml and as the rust-just dev dependency; keep one")
    floor = _FLOOR.search(str(toml_table(ctx.toml(ctx.py("pyproject.toml")), "tool", "uv").get("required-version", "")))
    if "uv" in pins and floor and _numbers(pins["uv"][1]) < _numbers(floor.group(1)):
        problems.append(f"uv {pins['uv'][1]} is below [tool.uv] required-version {floor.group()}")
    sdk = _godot_sdk(ctx)
    if "godot" in pins and sdk and not pins["godot"][1].removeprefix("v").startswith(sdk):
        problems.append(f"godot {pins['godot'][1]} differs from the csproj's Godot.NET.Sdk/{sdk}")
    return problems


def _example(needed: dict[str, str]) -> str:
    return " ".join(f'{tool} = "x.y.z"' for tool in needed)


def _installs_locked(ctx: Context) -> bool:
    gate = gate_graph.load(ctx)
    return gate is not None and "mise install --locked" in gate.text


@check("stack.tool-pins", "every tool the repo runs is pinned exactly in mise.toml and locked in mise.lock", layer="stack")
def tool_pins(ctx: Context) -> Finding:
    wanted_tools = needed(ctx)
    if not wanted_tools:
        return not_applicable("the repo runs no tool blueprint pins (uv, just, prek, bd, rg, ast-grep, godot)")
    wanted = ", ".join(f"{tool} ({why})" for tool, why in wanted_tools.items())
    if ctx.read(_MISE) is None:
        return not_set_up(
            f"no mise.toml; the repo runs {wanted}",
            f"write .config/mise.toml with an exact version per tool ([tools] {_example(wanted_tools)}), "
            f"run `mise lock`, commit both, and add {_INSTALL} (ADR 0024)",
        )
    pins = _pins(ctx)
    problems = [f"{tool} is not pinned (the repo runs it: {why})" for tool, why in wanted_tools.items() if tool not in pins]
    machine_owned = floored()
    problems += [
        f"{tool} {version!r} is not an exact version"
        for tool, (key, version) in pins.items()
        if not exact_version(key, version) and not (tool in machine_owned and _FLOOR.match(version))
    ]
    problems += _cross_file(ctx, pins)
    if "git-lfs" in pins:
        problems.append(
            "git-lfs is pinned in mise.toml: its shim breaks `git clone` in an untrusted checkout "
            "(git calls it as a filter before `mise trust` can run); remove the pin and install git-lfs with the system package manager"
        )
    if ctx.read(_LOCK) is None:
        problems.append("no mise.lock: run `mise lock` and commit it")
    else:
        locked = _locked(ctx)
        problems += [
            f"{tool} {version} is not in mise.lock (run `mise lock`)"
            for tool, (key, version) in pins.items()
            if version not in locked.get(key, set()) and not (tool in machine_owned and _FLOOR.match(version))
        ]
        problems += _lock_platform_gaps(ctx)
    if not _installs_locked(ctx):
        problems.append(f"no {_INSTALL}: the user's own `latest` tools would make `--locked` fail")
    if problems:
        return failing("; ".join(problems), f"fix each pin in mise.toml, then {_lock_command(ctx)} and commit both (ADR 0024)")
    return passing(f"{len(pins)} tools pinned and locked: " + ", ".join(f"{t} {v}" for t, (_, v) in sorted(pins.items())))


@check(
    "stack.agent-cli-pins",
    "mise.toml pins no agent CLI (codex, claude code, opencode, gemini): they update themselves on each machine",
    layer="stack",
)
def agent_cli_pins(ctx: Context) -> Finding:
    if ctx.read(_MISE) is None:
        return not_applicable("no mise.toml")
    known = agent_clis()
    found = {tool: known[tool] for tool in _pins(ctx) if tool in known}
    if found:
        return failing(
            "; ".join(f"{tool} is pinned in mise.toml, but {why}: an exact pin is false the day it updates" for tool, why in found.items()),
            "remove the pin and its mise.lock entry (`mise lock`); each person installs and updates their own agent CLI (ADR 0024)",
        )
    return passing("no self-updating agent CLI is pinned")


@check(
    "stack.tools-installed",
    "each pinned tool on this machine's PATH is the version mise.toml pins",
    audit_only=True,
    layer="stack",
)
def tools_installed(ctx: Context) -> Finding:
    pins = {t: v for t, (_, v) in _pins(ctx).items() if t in VERSION_ARGV}
    uv_drift = _rust_just_drift(ctx) if _rust_just(ctx) else None
    if not pins and uv_drift is None:
        return not_applicable("mise.toml pins no tool blueprint knows how to ask for its version")
    drift, untrusted = _probe(ctx, pins)
    if untrusted:
        return failing(
            f"this machine's mise refuses the repo's config: {'; '.join(untrusted)}",
            "run `mise trust` in the repo (it runs the config: an owner's yes), then re-run the audit",
            FixedBy.OWNER,
        )
    if uv_drift is not None and not drift:
        return uv_drift
    if drift:
        return failing(
            "; ".join(drift) + " on this machine's PATH",
            'run `just tools` (mise install --locked), then put mise first on PATH: `eval "$(mise activate zsh)"` (or bash) in the '
            "shell's rc file, or prepend ~/.local/share/mise/shims; a brew or system copy earlier on PATH wins otherwise",
        )
    return passing("installed as pinned: " + ", ".join(f"{t} {v}" for t, v in pins.items()))


def _probe(ctx: Context, pins: dict[str, str]) -> tuple[list[str], list[str]]:
    minimum = _just_minimum(ctx)
    drift: list[str] = []
    untrusted: list[str] = []
    for tool, pinned in sorted(pins.items()):
        done = ctx.run(*VERSION_ARGV[tool], timeout=30)
        if done is None:
            drift.append(f"{tool} is not installed")
            continue
        if done.returncode != 0 and (complaint := _trust_complaint(done.stderr)) is not None:
            untrusted.append(f"{tool}: {complaint}")
            continue
        said = versions.printed_release(done.stdout) if done.returncode == 0 else None
        if said is None:
            drift.append(f"{tool} is not installed")
        elif tool == "just" and minimum is not None and _numbers(said) < _numbers(minimum):
            drift.append(f"just {said} is below the justfile's minimum-version {minimum}")
        elif (floor := _FLOOR.match(pinned)) and tool in floored():
            if _numbers(said) < _numbers(floor.group(1)):
                drift.append(f"{tool} {said} (floor {floor.group()})")
        elif _numbers(said) != _numbers(pinned.removeprefix("v")):
            drift.append(f"{tool} {said} (pin {pinned})")
    return drift, untrusted


def _rust_just_drift(ctx: Context) -> Finding | None:
    minimum = _just_minimum(ctx)
    done = ctx.run(gate_graph.just_command(ctx), "--version", timeout=30) if minimum is not None else None
    said = versions.printed_release(done.stdout) if done is not None and done.returncode == 0 else None
    if minimum is None or said is None or _numbers(said) >= _numbers(minimum):
        return None
    return failing(
        f"just {said} is below the justfile's minimum-version {minimum}",
        "just comes from the `rust-just` dev dependency: raise its pin in pyproject.toml to the minimum-version, then `uv sync`",
    )


def _just_minimum(ctx: Context) -> str | None:
    gate = gate_graph.load(ctx)
    found = gate_graph.MINIMUM_VERSION.search(gate.text) if gate is not None else None
    return found.group(1) if found else None


def _trust_complaint(stderr: str) -> str | None:
    if "mise" not in stderr.lower():
        return None
    return next((line.strip() for line in stderr.splitlines() if "not trusted" in line.lower()), None)
