from __future__ import annotations

import fnmatch
import re
from functools import partial
from typing import TYPE_CHECKING

from blueprint.fix import Fix
from blueprint.model import FixedBy, Sub, check, check_each, dockerfiles, failing, not_applicable, not_set_up, passing, toml_table, walk
from blueprint.tools import mise as mise_tool
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.model import Context, Finding, Profile

_STACK = "python-uv"
_PIN = re.compile(r"^(\d+)\.(\d+)(?:\.\d+(?:(?:a|b|rc)\d+)?)?$")
_LOWER = re.compile(r">=\s*(\d+)\.(\d+)")
_UV_IMAGE = re.compile(r"--from=ghcr\.io/astral-sh/uv(?::([^\s@/]+))?")


def _with_uv_floor(text: str, version: str) -> str:
    line = f'required-version = ">={version}"\n'
    header = re.search(r"(?m)^\[tool\.uv\][ \t]*(?:#.*)?(?:\n|$)", text)
    if header is None:
        return text.rstrip() + "\n\n[tool.uv]\n" + line
    prefix = text[: header.end()]
    return prefix + ("" if prefix.endswith("\n") else "\n") + line + text[header.end() :]


def _python_version_fix(ctx: Context) -> Fix | None:
    creates: dict[str, str] = {}
    version = _mise_pin(ctx, "python")
    ranges = _ranges(ctx)
    if (
        ctx.read(ctx.py(".python-version")) is None
        and _PIN.fullmatch(version)
        and all(
            "<" not in spec and (low := _lower(spec)) is not None and tuple(map(int, version.split(".")[:2])) >= low
            for spec in ranges.values()
        )
    ):
        creates[ctx.py(".python-version")] = version + "\n"
    return Fix(creates=creates) if creates else None


def _uv_version_fix(ctx: Context) -> Fix | None:
    edits: dict[str, Callable[[str], str]] = {}
    if _uv_version(ctx).verdict.is_bad and (pinned := _uv_pin(ctx)) is not None:
        if ctx.read(ctx.py(uv_tool.CONFIG)) is not None:
            edits[ctx.py(uv_tool.CONFIG)] = lambda text: f'required-version = ">={pinned[0]}"\n' + text
        else:
            edits[ctx.py("pyproject.toml")] = partial(_with_uv_floor, version=pinned[0])
    return Fix(edits=edits) if edits else None


def _ranges(ctx: Context) -> dict[str, str]:
    root = ctx.toml(ctx.py("pyproject.toml"))
    found = {".": str(toml_table(root, "project").get("requires-python", ""))}
    members = toml_table(root, "tool", "uv", "workspace").get("members", [])
    entries: list[object] = members if isinstance(members, list) else []
    patterns = [str(m) for m in entries]
    base = ctx.path(ctx.py_folder())
    for path in walk(base, "pyproject.toml"):
        folder = path.parent.relative_to(base).as_posix()
        if folder != "." and any(fnmatch.fnmatch(folder, p) for p in patterns):
            found[folder] = str(toml_table(ctx.toml(ctx.py(f"{folder}/pyproject.toml")), "project").get("requires-python", ""))
    return {folder: spec for folder, spec in found.items() if spec or folder == "."}


def _lower(spec: str) -> tuple[int, int] | None:
    match = _LOWER.search(spec)
    return (int(match.group(1)), int(match.group(2))) if match else None


def _pin(ctx: Context) -> tuple[tuple[int, int] | None, Finding]:
    text = ctx.read(ctx.py(".python-version"))
    if text is None:
        return None, not_set_up("no .python-version", "uv python pin 3.12 (X.Y or X.Y.Z, the version you run); commit it", FixedBy.AUTO)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    match = _PIN.match(lines[0]) if len(lines) == 1 else None
    if match is None:
        return None, failing(
            f".python-version says {' | '.join(lines) or 'nothing'}; want one X.Y or X.Y.Z line",
            "write one line, e.g. 3.12 (or 3.15.0a1 for a pre-release); .python-version is the only place the version is pinned",
        )
    pin = (int(match.group(1)), int(match.group(2)))
    below = [f"{folder} ({spec})" for folder, spec in _ranges(ctx).items() if (low := _lower(spec)) is not None and pin < low]
    if below:
        return pin, failing(f"pin {lines[0]} is below requires-python of {', '.join(below)}", "pin a version inside every member's range")
    return pin, passing(f".python-version {lines[0]}")


def _range(ctx: Context) -> Finding:
    ranges = _ranges(ctx)
    missing = [folder for folder, spec in ranges.items() if not spec and folder == "." and len(ranges) == 1]
    if missing:
        return not_set_up("no requires-python in pyproject.toml", 'add requires-python = ">=X.Y" under [project]')
    capped = [f"{folder} ({spec})" for folder, spec in ranges.items() if "<" in spec]
    if capped:
        return failing(
            f"upper bound on requires-python: {', '.join(capped)}", 'drop the cap: ">=X.Y" only; a cap blocks installs on new Pythons'
        )
    no_floor = [folder for folder, spec in ranges.items() if spec and _lower(spec) is None]
    if no_floor:
        return failing(f"requires-python without a >= floor: {', '.join(no_floor)}", 'write requires-python = ">=X.Y"')
    return passing("; ".join(f"{folder}: {spec}" for folder, spec in ranges.items() if spec))


def _uv_version(ctx: Context) -> Finding:
    for rel in (uv_tool.CONFIG, "pyproject.toml"):
        data = ctx.toml(ctx.py(rel))
        floor = (data if rel == uv_tool.CONFIG else toml_table(data, "tool", "uv")).get("required-version")
        if floor:
            return passing(f"{rel}: required-version {floor}")
    return not_set_up(
        "no [tool.uv] required-version",
        'add [tool.uv] required-version = ">=<the uv you run>"',
        FixedBy.AUTO,
    )


def _mise_pin(ctx: Context, name: str) -> str:
    tools = toml_table(ctx.toml(mise_tool.CONFIG), "tools")
    spec = tools.get(name)
    return str(toml_table(tools, name).get("version", "")) if isinstance(spec, dict) else str(spec or "")


def _uv_pin(ctx: Context) -> tuple[str, str] | None:
    version = _mise_pin(ctx, "uv")
    return (version, mise_tool.CONFIG) if re.match(r"^\d+\.\d+\.\d+$", version) else None


def _uv_images(ctx: Context) -> Finding:
    copies = [
        p for p in dockerfiles(ctx.repo, ctx.profile.ignore) if _UV_IMAGE.search(p.read_text(encoding="utf-8", errors="replace"))
    ]  # lossy-ok: parse
    if not copies:
        return passing("no image copies uv")
    pinned = _uv_pin(ctx)
    if pinned is None:
        return not_set_up(
            "an image installs uv, and no exact uv pin to compare it with", 'pin uv exactly in mise.toml (`uv = "X.Y.Z"`, ADR 0024)'
        )
    pin, where = pinned
    problems: list[str] = []
    for p in copies:
        tags = {m.group(1) or "no tag" for m in _UV_IMAGE.finditer(p.read_text(encoding="utf-8", errors="replace"))}  # lossy-ok: parse
        problems += [f"{p.relative_to(ctx.repo).as_posix()} copies uv:{tag}, the pin is {pin}" for tag in sorted(tags) if tag != pin]
    if problems:
        return failing("; ".join(problems), f"install uv {pin} ({where}) in every image: `COPY --from=ghcr.io/astral-sh/uv:{pin}`")
    return passing(f"images install uv {pin}, the {where} pin")


_ROWS = {
    "python-pin": ".python-version pins one X.Y, inside every requires-python range",
    "python-range": 'requires-python is ">=X.Y" everywhere, with no upper cap',
    "uv-version": "uv's version floor is declared ([tool.uv] required-version)",
    "uv-images": "container images install the pinned uv, not the newest",
}


def _python_uv(profile: Profile) -> bool:
    return _STACK in profile.stacks


@check(
    "stack.python-uv.python-pin",
    _ROWS["python-pin"],
    layer="stack",
    applies=_python_uv,
    applies_when="the python-uv stack is detected",
    fix=_python_version_fix,
)
def python_version(ctx: Context) -> Finding:
    return _pin(ctx)[1]


@check(
    "stack.python-uv.uv-version",
    _ROWS["uv-version"],
    layer="stack",
    applies=_python_uv,
    applies_when="the python-uv stack is detected",
    fix=_uv_version_fix,
)
def uv_version(ctx: Context) -> Finding:
    return _uv_version(ctx)


@check_each("stack.python-pin", "python-uv repos pin Python and uv once, honestly, and images read the pins", layer="stack")
def python_pin(ctx: Context) -> list[Sub]:
    if _STACK not in ctx.profile.stacks:
        return []
    findings = {
        "python-range": _range(ctx),
        "uv-images": _uv_images(ctx),
    }
    return [Sub(f"stack/{_STACK}", f"stack.{_STACK}.{row}", _ROWS[row], finding) for row, finding in findings.items()]


@check(
    "stack.python-installed",
    "the Python .python-version pins is installed on this machine (uv finds it)",
    audit_only=True,
    layer="stack",
)
def python_installed(ctx: Context) -> Finding:
    if _STACK not in ctx.profile.stacks or ctx.read(ctx.py(".python-version")) is None:
        return not_applicable("no python-uv pin to look for")
    done = ctx.run("uv", "python", "find", timeout=30)
    if done is None:
        return failing("uv is not installed, so the pinned Python cannot be found", "run `just tools` (mise install --locked)")
    pinned = (ctx.read(ctx.py(".python-version")) or "").strip().splitlines()[0]
    if done.returncode != 0:
        return failing(
            f"no Python {pinned} on this machine (uv python find: {done.stderr.strip() or 'nothing'})", f"run `uv python install {pinned}`"
        )
    return passing(f"Python {pinned} found: {done.stdout.strip()}")
