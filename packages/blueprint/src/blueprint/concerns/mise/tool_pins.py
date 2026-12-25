"""Tool pins: every tool the repo runs is pinned exactly in mise.toml, locked in mise.lock, installed at that version.

ADR 0024. Two machines sharing one Dolt remote ran bd 1.1.2 and 1.3.1, and the newer one migrated the schema
under the older; just, prek and the Godot editor had no pin at all. mise pins them; the languages keep their
own pin files (`.python-version` is uv's, `global.json` is the .NET SDK's), and just stays with uv where it is
the `rust-just` dev dependency (ADR 0023), so nothing is pinned twice.
Research: docs/research/blueprint-skill/research/toolchain-installer.md.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import code_files, gate_graph, gate_js, hook_config, versions
from blueprint.concerns.stacks.profile_data import load_profiles
from blueprint.model import FixedBy, check, failing, not_applicable, not_set_up, passing, toml_table, uses_beads
from blueprint.tools import biome as biome_tool
from blueprint.tools import mise as mise_tool

if TYPE_CHECKING:
    from blueprint.model import Context, Finding

_MISE, _LOCK = mise_tool.CONFIG, mise_tool.LOCK
# PEP 440 release segments have no fixed component count. Full matching keeps selectors out of suffixes too.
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
# A tool's mise key names its source (`github:gastownhall/beads`); these sources ship the tool under another name.
_ALIASES = {"beads": "bd", "ripgrep": "rg"}
# How each tool says its version, for the audit; a tool not listed here is not asked.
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
    "actionlint": ("actionlint", "--version"),
    "hadolint": ("hadolint", "--version"),
}
_TOOLS = Path(__file__).resolve().parent.parent.parent / "tools.toml"
_INSTALL = (
    'a recipe (`just tools`) that runs `MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" '
    "MISE_SYSTEM_CONFIG_FILE=/nonexistent/mise/config.toml mise install --locked`"
)


def _rust_just(ctx: Context) -> bool:
    """Whether just comes from uv: `rust-just` in a dependency group of the ROOT pyproject (`uv run just` runs at the root, ADR 0023).

    A repo whose Python stack lives in `backend/` has no root project to run it from: its `just` is pinned in mise.toml (ADR 0034).
    """
    groups = toml_table(ctx.toml("pyproject.toml"), "dependency-groups")
    return any(isinstance(deps, list) and any(str(d).startswith("rust-just") for d in deps) for deps in groups.values())


def needed(ctx: Context) -> dict[str, str]:
    """Each tool the repo runs, with what says so."""
    needed: dict[str, str] = {}
    profiles = load_profiles()
    for stack in ctx.profile.stacks:
        if profile := profiles.get(stack):
            needed.update(profile.pins)
    if ctx.profile.stacks:
        # Agents search with rg and bulk-edit with ast-grep (docs/agents/editing.md); unpinned, each hunts for a binary on disk.
        needed["rg"] = "agent search and counts"
        needed["ast-grep"] = "agent bulk edits"
    if code_files.listed(ctx.repo, code_files.SHELL, ctx.listing()):
        needed.setdefault("shellcheck", "a tracked shell file (the gate's `scripts` step)")
    if gate_js.loose(ctx.repo, ctx.listing()):
        needed.setdefault(biome_tool.NAME, "loose JavaScript (the gate's `js-lint` step)")
    if hook_config.read(ctx) is not None:
        needed["prek"] = hook_config.locate(ctx.repo)
    if uses_beads(ctx.profile):
        needed["bd"] = ".beads/"
    if ctx.read("justfile") is not None and not _rust_just(ctx):
        needed["just"] = "justfile"
    # git-lfs is deliberately absent: git runs it as a filter during `git clone`, before `mise trust` can run, so a mise
    # shim breaks cloning an untrusted checkout. It comes from the system package manager.
    if any(name == "godot" for name, _ in ctx.profile.frameworks):
        needed["godot"] = "project.godot"
    return needed


def agent_clis() -> dict[str, str]:
    """Each self-updating agent CLI's tool name -> why it is never pinned (`tools.toml`)."""
    rows = tomllib.loads(_TOOLS.read_text(encoding="utf-8")).get("agent-cli", [])
    return {str(name): str(row["why"]) for row in rows for name in row["names"]}


def floored() -> frozenset[str]:
    """The machine-owned tools mise.toml states a minimum for, not an exact pin."""
    return frozenset(tomllib.loads(_TOOLS.read_text(encoding="utf-8")).get("floor", {}).get("tools", []))


def two_component() -> frozenset[str]:
    """Tools whose releases are numbered x.y, so `3.14` is their exact version (`tools.toml`)."""
    return frozenset(tomllib.loads(_TOOLS.read_text(encoding="utf-8")).get("two-component", {}).get("tools", []))


def platform_independent() -> frozenset[str]:
    """Backends whose lock entries carry no per-platform data (`tools.toml`)."""
    return frozenset(tomllib.loads(_TOOLS.read_text(encoding="utf-8")).get("platform-independent", {}).get("backends", []))


def exact_version(key: str, version: str) -> bool:
    """Whether a mise tool names an exact version under its ecosystem's release scheme."""
    if key.startswith(("pipx:", "uv:")):
        return _PYTHON_EXACT.fullmatch(version) is not None
    if re.split(r"[:/]", key)[-1] in two_component() and versions.is_two_part(version):
        return True
    return versions.is_release(version)


def _name(key: str, spec: object) -> str:
    """The tool a mise entry installs: its `bin`/`rename_exe`, else the last part of its key."""
    named = (spec.get("rename_exe") or spec.get("bin")) if isinstance(spec, dict) else None
    tail = re.split(r"[:/]", key)[-1]
    return str(named) if named else _ALIASES.get(tail, tail)


def _version(spec: object) -> str:
    return str(spec.get("version", "")) if isinstance(spec, dict) else str(spec)


def _numbers(text: str) -> tuple[int, ...]:
    found = _NUMBERS.search(text)
    return tuple(int(n) for n in found.group().split(".")) if found else ()


def _pins(ctx: Context) -> dict[str, tuple[str, str]]:
    """tool name -> (mise key, pinned version)."""
    return {_name(key, spec): (key, _version(spec)) for key, spec in toml_table(ctx.toml(_MISE), "tools").items()}


def _locked(ctx: Context) -> dict[str, set[str]]:
    """mise key -> the versions mise.lock holds for it."""
    found: dict[str, set[str]] = {}
    for key, entries in toml_table(ctx.toml(_LOCK), "tools").items():
        rows = entries if isinstance(entries, list) else [entries]
        found[key] = {str(e.get("version", "")) for e in rows if isinstance(e, dict)}
    return found


def _os_restricted(spec: object) -> bool:
    return isinstance(spec, dict) and bool(spec.get("os"))


def _lock_command(ctx: Context) -> str:
    """The command that refreshes the lock; `mise lock` deletes the tracked files under .config/mise/locks, so the fix restores them."""
    kept = ctx.path(".config/mise/locks")
    if kept.is_dir() and any(p.is_file() for p in sorted(kept.rglob("*"))):
        return "`mise lock`, then restore what it removed with `git checkout -- .config/mise/locks`"
    return "`mise lock`"


def _lock_platform_gaps(ctx: Context) -> list[str]:
    """Tools locked for fewer platforms than the lock's other tools: `mise install --locked` fails there (shelf-nbmm.140).

    The platforms the lock declares are the union over the tools that run everywhere; an `os`-restricted tool is exempt, a
    platform the entry lists in `unsupported_platforms` is a settled state (the tool ships nothing there), and a registry
    backend (npm, pipx, cargo ...) has no per-platform data at all (shelf-nbmm.205).
    """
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
    """The Godot.NET.Sdk version a csproj beside project.godot pins."""
    for _, root in ctx.profile.frameworks:
        for csproj in sorted(ctx.path(root).glob("*.csproj")):
            if found := re.search(
                r"Godot\.NET\.Sdk/(\d+\.\d+\.\d+)", csproj.read_text(encoding="utf-8", errors="replace")
            ):  # lossy-ok: parse: the text is matched for a yes/no or one value, never stored or hashed
                return found.group(1)
    return None


def _cross_file(ctx: Context, pins: dict[str, tuple[str, str]]) -> list[str]:
    """Pins that disagree with each other (the language pin files' copies are `stack.one-owner`)."""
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
    """Whether a recipe of the gate's file installs the lock (any name: `bootstrap` often means onboarding already)."""
    gate = gate_graph.load(ctx)
    return gate is not None and "mise install --locked" in gate.text


@check("stack.tool-pins", "every tool the repo runs is pinned exactly in mise.toml and locked in mise.lock", layer="stack")
def tool_pins(ctx: Context) -> Finding:
    """Read mise.toml and mise.lock against the tools the repo's files say it runs; no network."""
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
    """Read mise.toml for a pinned tool `tools.toml` lists as self-updating; no network. The pin enforces it (ADR 0018)."""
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
    """Ask each pinned tool its version through PATH, the way the gate will find it."""
    pins = {t: v for t, (_, v) in _pins(ctx).items() if t in VERSION_ARGV}
    uv_drift = _rust_just_drift(ctx) if _rust_just(ctx) else None
    if not pins and uv_drift is None:
        return not_applicable("mise.toml pins no tool blueprint knows how to ask for its version")
    drift, untrusted = _probe(ctx, pins)
    if untrusted:
        # One untrusted config makes every mise-managed probe refuse the same way, so any not-installed
        # diagnoses beside it are the same cause misread (live run #6: three wrong remediations).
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
    """(drift, untrusted): what each pinned tool says against its pin, and the probes a mise shim refused over trust."""
    minimum = _just_minimum(ctx)
    drift: list[str] = []
    untrusted: list[str] = []
    for tool, pinned in sorted(pins.items()):
        done = ctx.run(*VERSION_ARGV[tool], timeout=30)
        if done is None:
            drift.append(f"{tool} is not installed")
            continue
        # A mise shim over an untrusted mise.toml refuses before the tool runs; that is a trust problem,
        # not a missing install, and its error text may carry numbers (a mise version) that are not the tool's.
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
    """The rust-just copy (uv's pin, not mise's) older than the justfile's minimum-version: None when it meets it or nothing says."""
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
    """The `set minimum-version` the rendered gate declares: the one source `tools-installed` holds just to."""
    gate = gate_graph.load(ctx)
    found = gate_graph.MINIMUM_VERSION.search(gate.text) if gate is not None else None
    return found.group(1) if found else None


def _trust_complaint(stderr: str) -> str | None:
    """The stderr line saying a mise shim refused over an untrusted config, or None when stderr says something else."""
    if "mise" not in stderr.lower():
        return None
    return next((line.strip() for line in stderr.splitlines() if "not trusted" in line.lower()), None)
