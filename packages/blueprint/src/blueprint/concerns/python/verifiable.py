"""Category 1 of "verify by type and lint, not by test": checks whose whole mechanism is tool config, with no change to the code's syntax.

Five rows, each reading the repo's config and judging it against a fixed set:

- `pyrefly-errors`: the type-checker error kinds that catch what a test would otherwise have to (a forgotten `await`, a written `Any`,
  an `Any` leaking out of a typed function, a suppression that suppresses nothing) are all `error`. `explicit-any` is the owner's call
  (2026-12-03: no written `Any`); a package not clean yet switches it off in its own sub-config, as a visible ledger. Not
  `unused-call-result`: 3,933 hits in the shelf, too noisy to be a gate.
- `ruff-rules-kept`: the ruff rules that replace a test of a known Python trap stay selected (a closure bound late, a mutable default, a
  shared class attribute, a `global`, a loop variable overwritten, a builtin shadowed, a redefinition, blocking calls in async code).
- `pure-core-imports`: a pure core a repo declares (`[tool.blueprint.verify] pure-core = ["app.core"]`) has an import-linter `forbidden`
  contract against the ambient modules (clock, environment, sockets, randomness); with `include_external_packages = true` that reads
  `core.logic -> time (l.1)`. Passes when no core is declared.
- `platform-typecheck`: a repo that claims more than one OS (`[tool.blueprint.verify] platforms = ["win32", "linux"]`) runs a type check per
  platform, because pyrefly's `--python-platform` does not apply typeshed's platform gating and mypy does (`os.getuid` on win32,
  `msvcrt.getch` on linux). Not applicable when no platforms are claimed.
- `acyclic-siblings`: each python service package is named (exactly, or by `*` / `**`) by an import-linter `acyclic_siblings` contract;
  one over a sub-package or a neighbour leaves its folders free to cycle. Every way of the tool to check less fails too
  (`blueprint.tools.importlinter`): an exception is blueprint's own override, never the tool's. It reads the declaration;
  `lint-imports` refuses the cycle. The finding prints the contract to add and changes nothing: the consumer's layers are its own.
"""

from __future__ import annotations

import configparser
import posixpath
from typing import TYPE_CHECKING

from blueprint import ruff_rules
from blueprint.concerns.stacks import stack
from blueprint.config import VerifyConfig, tool
from blueprint.model import FixedBy, as_tables, check, failing, not_applicable, passing, toml_table
from blueprint.profile import load_state
from blueprint.tools.importlinter import ACYCLIC, partial_runs, read_config
from blueprint.tools.pyrefly import FILE as PYREFLY_FILE

if TYPE_CHECKING:
    from blueprint.model import Context, Finding, Profile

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
    "then break the cycles `lint-imports` names; layers stay as they are. A cycle is never silenced with a setting of the tool: an "
    "exception is an `[[override]]` of `stack.python-uv.acyclic-siblings` in .config/blueprint.toml, with the owner's yes"
)
_NOT_PACKAGES = frozenset({"tests", "test", "docs", "scripts"})
_PYTHON = frozenset({"python", "python-uv"})


def _uv_stack(profile: Profile) -> bool:
    return "python-uv" in profile.stacks


def _toml(ctx: Context, name: str) -> dict[str, object]:
    """The parsed file in the Python folder; empty when absent or malformed (the types and linter rows judge that)."""
    return dict(ctx.toml(ctx.py(name)))


def _subtable(data: dict[str, object], *keys: str) -> dict[str, object]:
    node: object = data
    for key in keys:
        node = node.get(key) if isinstance(node, dict) else None
    return node if isinstance(node, dict) else {}


def _pyrefly(ctx: Context) -> dict[str, object] | None:
    """The pyrefly config's table (pyrefly.toml wins, as pyrefly reads it first) with the `errors` of the config it `extends` under
    its own, or None when the repo has none."""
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
    layer="stack",
)
def pyrefly_errors(ctx: Context) -> Finding:
    """Each kind of `PYREFLY_KINDS` is set to `error` in `[errors]` (a kind set false or left to a default fails)."""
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
    layer="stack",
)
def ruff_rules_kept(ctx: Context) -> Finding:
    """Each code of `RUFF_CODES` is selected by the repo's lint config (by itself, its family, or `ALL`) and not ignored."""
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
    """`[verify]` of the state file and `[tool.blueprint.verify]` of the project's pyproject.toml."""
    return tool(ctx.repo, pyproject=_toml(ctx, "pyproject.toml"))[0].verify


def _forbids(contract: dict[str, object], core: str) -> list[str]:
    """The ambient modules a `forbidden` contract bans for `core`, or none when it does not name the core as a source."""
    sources = contract.get("source_modules", [])
    covers = isinstance(sources, list) and any(core == s or core.startswith(f"{s}.") for s in map(str, sources))
    banned = contract.get("forbidden_modules", [])
    return [m for m in map(str, banned) if m in AMBIENT_MODULES] if covers and isinstance(banned, list) else []


@check(
    "stack.python-uv.pure-core-imports",
    "a declared pure core imports no ambient module (clock, environment, sockets, randomness): an import-linter forbidden contract says so",
    applies=_uv_stack,
    layer="stack",
)
def pure_core_imports(ctx: Context) -> Finding:
    """Every module in `[tool.blueprint.verify] pure-core` is a source of a `forbidden` contract over `AMBIENT_MODULES`."""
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
    layer="stack",
)
def platform_typecheck(ctx: Context) -> Finding:
    """Each platform in `[tool.blueprint.verify] platforms` is named by a `mypy --platform <p>` command the gate reaches."""
    platforms = _verify_table(ctx).platforms
    if len(platforms) < 2:  # one OS is no multi-OS claim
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
    """The service's import packages: those under `src/`, else those beside its pyproject.toml."""
    base = ctx.repo / folder
    found = sorted(p.parent.name for p in base.glob("src/*/__init__.py"))
    return found or sorted(p.parent.name for p in base.glob("*/__init__.py") if p.parent.name not in _NOT_PACKAGES)


def _contract(packages: list[str]) -> str:
    listed = ", ".join(f'"{p}"' for p in packages)
    return f'[[tool.importlinter.contracts]]\nname = "no import cycles between siblings"\ntype = "{ACYCLIC}"\nancestors = [{listed}]\n'


def _service_folders(ctx: Context) -> list[str]:
    """Each python service folder as a path prefix ("" is the root): declared modules and detected ones; a uv workspace root is none."""
    found = {m.path for m in load_state(ctx.repo, ctx.today).modules if m.stack in _PYTHON}
    found |= {folder for stack, folder in ctx.profile.stack_folders if stack == "python-uv"} or {"."}
    prefixes = sorted("" if f in {".", ""} else f"{f}/" for f in found)
    return [p for p in prefixes if "workspace" not in toml_table(ctx.toml(f"{p}pyproject.toml"), "tool", "uv")]


@check(
    "stack.python-uv.acyclic-siblings",
    "import cycles between sibling folders are refused: an import-linter `acyclic_siblings` contract names each service package",
    applies=_uv_stack,
    layer="stack",
)
def acyclic_siblings(ctx: Context) -> Finding:
    """Every package of every python service with an import-linter config is fully read by an `acyclic_siblings` contract."""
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
        if config is None or not (packages := _packages(ctx, folder)):
            continue
        named = config.ancestors
        claimed = [p for p in packages if named & _EVERY or p in named]
        if missing := [p for p in packages if p not in claimed]:
            gaps.append(f"no `{ACYCLIC}` contract in {config.file} covers {', '.join(missing)}")
            fixes.append(f"add to {config.file}:\n{_contract(missing)}")
        if unread := [p for p in claimed if p not in config.roots]:
            gaps.append(f"{config.file}: {', '.join(unread)} is no `root_package`, so the `{ACYCLIC}` contract never reads it")
            fixes.append(f"name {', '.join(unread)} in `root_packages` of {config.file}")
        if narrowings := config.narrowings():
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
