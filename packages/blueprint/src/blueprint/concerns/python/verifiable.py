from __future__ import annotations

import configparser
import posixpath
from collections import Counter
from typing import TYPE_CHECKING

from blueprint import approvals, ruff_rules
from blueprint.concerns.stacks import stack
from blueprint.config import VerifyConfig, tool
from blueprint.model import FixedBy, as_list, as_tables, check, failing, not_applicable, passing, toml_table
from blueprint.profile import load_state
from blueprint.tools.importlinter import ACYCLIC, partial_runs, read_config
from blueprint.tools.pyrefly import FILE as PYREFLY_FILE
from blueprint.tools.setting_ignores import rule as setting_rule

if TYPE_CHECKING:
    from blueprint.model import Context, Finding, Profile
    from blueprint.tools.importlinter import Config

PYREFLY_KINDS = (
    "unused-coroutine",
    "explicit-any",
    "no-any-return-explicit",
    "no-any-return-implicit",
    "unused-ignore",
    "unused-type-ignore",
)
RUFF_CODES = ("B023", "B006", "RUF012", "PLW0603", "PLW2901", "A001", "F811", "ASYNC")
AMBIENT_MODULES = ("time", "os", "socket", "random", "datetime")
_EVERY = frozenset({"*", "**"})
_AFTER = (
    "then break the cycles `lint-imports` names; layers stay as they are. If the owner requests an import exception, use "
    "`blueprint exception add approval 'setting:importlinter.ignore-imports=source -> target' --file <config> "
    '--contract "<name>" --reason "<why>"`; ask one question in chat, then record their actual words with '
    '`blueprint exception yes <id> --said "<their words>"`'
)
_NOT_PACKAGES = frozenset({"tests", "test", "docs", "scripts"})
_PYTHON = frozenset({"python", "python-uv"})


def _uv_stack(profile: Profile) -> bool:
    return "python-uv" in profile.stacks


_UV_STACK = "the python-uv stack is detected"


def _toml(ctx: Context, name: str) -> dict[str, object]:
    return dict(ctx.toml(ctx.py(name)))


def _subtable(data: dict[str, object], *keys: str) -> dict[str, object]:
    node: object = data
    for key in keys:
        node = node.get(key) if isinstance(node, dict) else None
    return node if isinstance(node, dict) else {}


def _pyrefly(ctx: Context) -> dict[str, object] | None:
    if ctx.read(ctx.py(PYREFLY_FILE)) is not None:
        table = _toml(ctx, PYREFLY_FILE)
    else:
        table = _subtable(_toml(ctx, "pyproject.toml"), "tool", "pyrefly")
    if not table:
        return None
    extends = table.get("extends")
    if not isinstance(extends, str):
        return table
    base = dict(ctx.toml(posixpath.normpath(ctx.py(extends))))
    return base | table | {"errors": _subtable(base, "errors") | _subtable(table, "errors")}


@check(
    "stack.python-uv.pyrefly-errors",
    "the type checker raises the error kinds that replace a test to `error`: a forgotten await, an Any returned, an unused suppression",
    applies=_uv_stack,
    applies_when=_UV_STACK,
    layer="stack",
)
def pyrefly_errors(ctx: Context) -> Finding:
    config = _pyrefly(ctx)
    if config is None:
        return not_applicable("no pyrefly config; the types row judges that")
    errors = _subtable(config, "errors")
    missing = [k for k in PYREFLY_KINDS if errors.get(k) != "error"]
    if not missing:
        return passing(f"all {len(PYREFLY_KINDS)} kinds are errors: {', '.join(PYREFLY_KINDS)}")
    spelled = "".join(f'{k} = "error"\n' for k in missing)
    return failing(
        f"pyrefly error kinds not set to `error`: {', '.join(missing)}",
        f"add to [tool.pyrefly.errors] (or [errors] in pyrefly.toml):\n{spelled}",
        FixedBy.AGENT,
    )


@check(
    "stack.python-uv.ruff-rules-kept",
    "the ruff rules that replace a test of a known Python trap stay selected: " + ", ".join(RUFF_CODES),
    applies=_uv_stack,
    applies_when=_UV_STACK,
    layer="stack",
)
def ruff_rules_kept(ctx: Context) -> Finding:
    if not ruff_rules.has_lint_table(ctx):
        return not_applicable("no ruff lint config; the linter row judges that")
    dropped = [c for c in RUFF_CODES if not ruff_rules.selects(ctx, c)]
    if not dropped:
        return passing(f"all {len(RUFF_CODES)} are selected: {', '.join(RUFF_CODES)}")
    return failing(
        f"ruff rules no longer selected: {', '.join(dropped)}",
        "select them again in [tool.ruff.lint] select (their family, e.g. `B` for B023 and B006), or take them out of `ignore`",
        FixedBy.AGENT,
    )


def _verify_table(ctx: Context) -> VerifyConfig:
    return tool(ctx.repo, pyproject=_toml(ctx, "pyproject.toml"))[0].verify


def _forbids(contract: dict[str, object], core: str) -> list[str]:
    sources = contract.get("source_modules", [])
    covers = isinstance(sources, list) and any(core == s or core.startswith(f"{s}.") for s in map(str, sources))
    banned = contract.get("forbidden_modules", [])
    return [m for m in map(str, banned) if m in AMBIENT_MODULES] if covers and isinstance(banned, list) else []


@check(
    "stack.python-uv.pure-core-imports",
    "a declared pure core imports no ambient module (clock, environment, sockets, randomness): an import-linter forbidden contract says so",
    applies=_uv_stack,
    applies_when=_UV_STACK,
    layer="stack",
)
def pure_core_imports(ctx: Context) -> Finding:
    cores = _verify_table(ctx).pure_core
    if not cores:
        return passing("no pure core declared, so nothing to forbid (`[tool.blueprint.verify] pure-core = [...]` declares one)")
    linter = _subtable(_toml(ctx, "pyproject.toml"), "tool", "importlinter")
    contracts = [c for c in as_tables(linter.get("contracts")) if c.get("type") == "forbidden"]
    external = linter.get("include_external_packages") is True
    gaps: list[str] = []
    for core in cores:
        banned = {m for c in contracts for m in _forbids(c, core)}
        absent = [m for m in AMBIENT_MODULES if m not in banned]
        if absent:
            gaps.append(f"{core} may still import {', '.join(absent)}")
    if not external:
        gaps.append("`include_external_packages = true` is not set in [tool.importlinter], so a stdlib module is not in the graph")
    if not gaps:
        return passing(f"{', '.join(cores)}: a forbidden contract bans {', '.join(AMBIENT_MODULES)}")
    modules = ", ".join(f'"{m}"' for m in AMBIENT_MODULES)
    return failing(
        "; ".join(gaps),
        f'in [tool.importlinter] set `include_external_packages = true` and add a `type = "forbidden"` contract with '
        f"`source_modules` = the core and `forbidden_modules = [{modules}]`; pass the clock, environment and randomness in as parameters",
        FixedBy.AGENT,
    )


@check(
    "stack.python-uv.platform-typecheck",
    "a repo that claims more than one OS type-checks each: mypy --platform <os>, because pyrefly does not apply typeshed's platform gating",
    applies=_uv_stack,
    applies_when=_UV_STACK,
    layer="stack",
)
def platform_typecheck(ctx: Context) -> Finding:
    platforms = _verify_table(ctx).platforms
    if len(platforms) < 2:
        return not_applicable('no multi-OS claim (`[tool.blueprint.verify] platforms = ["win32", "linux"]` makes one)')
    gate = stack.gate_text(ctx)
    missing = [p for p in platforms if f"mypy --platform {p}" not in " ".join(gate.split()) and f"mypy --platform={p}" not in gate]
    if not missing:
        return passing(f"the gate runs mypy for {', '.join(platforms)}")
    return failing(
        f"the gate runs no `mypy --platform` for: {', '.join(missing)}",
        "add a recipe running `uv run mypy --platform <p> <paths>` per claimed platform to `just check` (`uv add --dev mypy`)",
        FixedBy.AGENT,
    )


def _packages(ctx: Context, folder: str) -> list[str]:
    base = ctx.repo / folder
    found = sorted(p.parent.name for p in base.glob("src/*/__init__.py"))
    return found or sorted(p.parent.name for p in base.glob("*/__init__.py") if p.parent.name not in _NOT_PACKAGES)


def _contract(packages: list[str]) -> str:
    listed = ", ".join(f'"{p}"' for p in packages)
    return f'[[tool.importlinter.contracts]]\nname = "no import cycles between siblings"\ntype = "{ACYCLIC}"\nancestors = [{listed}]\n'


def _service_folders(ctx: Context) -> list[str]:
    found = {m.path for m in load_state(ctx.repo, ctx.today).modules if m.stack in _PYTHON}
    found |= {folder for stack, folder in ctx.profile.stack_folders if stack == "python-uv"} or {"."}
    return sorted("" if f in {".", ""} else f"{f}/" for f in found)


def _service_packages(ctx: Context, folder: str) -> list[str]:
    members = as_list(toml_table(ctx.toml(f"{folder}pyproject.toml"), "tool", "uv", "workspace").get("members"))
    found = set(_packages(ctx, folder))
    for member in sorted(p for pattern in members for p in (ctx.repo / folder).glob(str(pattern)) if p.is_dir()):
        found.update(_packages(ctx, f"{folder}{member.relative_to(ctx.repo / folder).as_posix()}/"))
    return sorted(found)


def _import_narrowings(ctx: Context, config: Config) -> list[str]:
    narrowings = config.narrowings()
    counts: Counter[str] = Counter()
    for contract in config.acyclic:
        value = contract.get("ignore_imports", [])
        edges = value.splitlines() if isinstance(value, str) else [str(v) for v in as_list(value)]
        counts.update(edge.strip() for edge in edges if edge.strip())
    granted = approvals.granted(ctx.repo, ctx.today or approvals.local_today())
    if counts and all(granted.get((setting_rule("importlinter.ignore-imports", edge), config.file), 0) >= n for edge, n in counts.items()):
        narrowings = [value for value in narrowings if value != "`ignore_imports`"]
    return narrowings


@check(
    "stack.python-uv.acyclic-siblings",
    "import cycles between sibling folders are refused: an import-linter `acyclic_siblings` contract names each service package",
    applies=_uv_stack,
    applies_when=_UV_STACK,
    layer="stack",
)
def acyclic_siblings(ctx: Context) -> Finding:
    gaps: list[str] = []
    fixes: list[str] = []
    covered: list[str] = []
    for folder in _service_folders(ctx):
        try:
            config = read_config(ctx.read, ctx.toml, folder)
        except configparser.Error as error:
            where = f"{folder}setup.cfg or {folder}.importlinter"
            gaps.append(f"`lint-imports` cannot read its config, {where}: {' '.join(str(error).split())}")
            fixes.append(f"repair the ini file in {where}")
            continue
        if config is None or not (packages := _service_packages(ctx, folder)):
            continue
        named = config.ancestors
        claimed = [p for p in packages if named & _EVERY or p in named]
        if missing := [p for p in packages if p not in claimed]:
            gaps.append(f"no `{ACYCLIC}` contract in {config.file} covers {', '.join(missing)}")
            fixes.append(f"add to {config.file}:\n{_contract(missing)}")
        if unread := [p for p in claimed if p not in config.roots]:
            gaps.append(f"{config.file}: {', '.join(unread)} is no `root_package`, so the `{ACYCLIC}` contract never reads it")
            fixes.append(f"name {', '.join(unread)} in `root_packages` of {config.file}")
        if narrowings := _import_narrowings(ctx, config):
            gaps.append(f"{config.file} narrows the `{ACYCLIC}` contract: {', '.join(narrowings)}")
            fixes.append(f"remove from {config.file}: {', '.join(narrowings)}")
        covered += claimed
    if covered and (partial := partial_runs(stack.gate_text(ctx))):
        gaps.append(f"the gate runs only a chosen part of the contracts: `lint-imports` with {', '.join(partial)}")
        fixes.append("run `lint-imports` with no contract or config argument")
    if gaps:
        return failing("; ".join(gaps), "\n".join([*fixes, _AFTER]))
    if covered:
        return passing(f"an `{ACYCLIC}` contract names {', '.join(covered)}")
    return not_applicable("no python service package with an import-linter config (the architecture row judges that)")
