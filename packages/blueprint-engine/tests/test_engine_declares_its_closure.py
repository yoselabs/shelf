"""`blueprint-engine` declares every workspace package the engine runs, so a consumer's engine project pins one rev.

The engine is `blueprint`, `gate-runner`, `gate-runner-python` and `any-knowledge` (the agent-doc templates `blueprint` finds with
`find_spec`, so no import shows it). uv does not follow a git source's `workspace = true` links: a package the meta-package leaves out
is a package the consumer must source by hand, which is the many-numbers problem this package removes.
"""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

import blueprint

_PACKAGES = Path(blueprint.__file__).resolve().parents[2].parent  # packages/, beside the engine package: no root file is read
_ENGINE = ("blueprint", "gate-runner", "gate-runner-python", "any-knowledge")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_MODULE_NAMED = re.compile(r"""(?:"-m",\s*"|python3? -m |find_spec\(")([a-z_][a-z0-9_]*)""")


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.lower())


def _declared(package: str) -> set[str]:
    project = tomllib.loads((_PACKAGES / package / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    names = (_NAME.match(spec) for spec in project.get("dependencies", []))
    return {_normalize(found.group()) for found in names if found}


def _workspace() -> set[str]:
    return {path.parent.name for path in _PACKAGES.glob("*/pyproject.toml")}


def _closure(roots: tuple[str, ...]) -> set[str]:
    found: set[str] = set()
    pending = list(roots)
    while pending:
        package = pending.pop()
        if package in found:
            continue
        found.add(package)
        pending += sorted(_declared(package) & _workspace())
    return found


def _module_owners() -> dict[str, str]:
    return {
        entry.stem: src.parent.name for src in _PACKAGES.glob("*/src") for entry in src.iterdir() if entry.is_dir() or entry.suffix == ".py"
    }


def _runtime_references(package: str) -> set[str]:
    """Every workspace package the engine package's source imports, runs with `-m`, or locates with `find_spec`."""
    owners = _module_owners()
    names: set[str] = set()
    for source in sorted((_PACKAGES / package / "src").rglob("*.py")):
        text = source.read_text(encoding="utf-8")
        names.update(_MODULE_NAMED.findall(text))
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names.add(node.module.split(".")[0])
    return {owners[name] for name in names if name in owners} - {package}


def test_the_meta_package_declares_exactly_the_closure_of_the_engine() -> None:
    assert _declared("blueprint-engine") == _closure(_ENGINE)


def test_the_closure_covers_every_workspace_package_the_engine_uses_at_runtime() -> None:
    used = set().union(*(_runtime_references(package) for package in _ENGINE))
    assert used <= _declared("blueprint-engine")


def test_blueprint_declares_the_templates_package_it_locates_at_run_time() -> None:
    assert "any-knowledge" in _declared("blueprint")
