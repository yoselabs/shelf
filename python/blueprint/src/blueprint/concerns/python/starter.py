from __future__ import annotations

import json
import tomllib
from typing import TYPE_CHECKING

from blueprint import toml_spans
from blueprint.model import toml_table
from blueprint.model_walk import as_strs

if TYPE_CHECKING:
    from pathlib import Path


_MAIN = """from __future__ import annotations

import argparse

import uvicorn

from .greetings.routes import app


def main() -> None:
    argparse.ArgumentParser().parse_args()
    uvicorn.run(app)
"""
_ROUTES = """from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from .service import hello

if TYPE_CHECKING:
    from starlette.requests import Request


async def greeting(_request: Request) -> JSONResponse:
    return JSONResponse({{"message": hello()}})


app = Starlette(routes=[Route("/", greeting)])
"""
_SERVICE = "from __future__ import annotations\n\n\ndef hello() -> str:\n    return {greeting}\n"
_TEST = """from __future__ import annotations

import pytest
import uvicorn
from starlette.testclient import TestClient

from {package}.greetings.routes import app
from {package}.main import main


def test_greeting() -> None:
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {{"message": {greeting}}}


def test_server_wiring(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["server"])
    calls: list[object] = []
    monkeypatch.setattr(uvicorn, "run", calls.append)
    main()
    assert calls == [app]
"""
_HELP_TEST = """

@pytest.mark.parametrize(("flag", "code"), [("--help", 0), ("--unknown", 2)])
def test_server_arguments(monkeypatch: pytest.MonkeyPatch, flag: str, code: int) -> None:
    monkeypatch.setattr("sys.argv", ["{command}", flag])
    with pytest.raises(SystemExit) as result:
        main()
    assert result.value.code == code
"""
_LIBRARY_TEST = """from {package} import hello


def test_greeting() -> None:
    assert hello() == {greeting}
"""
_AGENTS = """# Working agreement

Gate: `just check`, bare. Tests: `just test`. Never bypass hooks or suppress findings.
Code: `src/`. Tests: `tests/`. Architecture: import-linter contracts in `pyproject.toml`.
Write a failing scenario before implementation. Preserve the coverage floor.
Track work in bd; keep task auto-push enabled. A repo without origin keeps tasks local until its owner adds one.
Code commits and pushes require the owner's explicit approval.
"""
_JUSTFILE = (
    'set shell := ["bash", "-euo", "pipefail", "-c"]\n'
    'export PATH := justfile_directory() / ".venv/bin" + ":" + `MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" '
    "MISE_SYSTEM_CONFIG_FILE=/nonexistent/mise/config.toml MISE_EXEC_AUTO_INSTALL=false mise exec -- printenv PATH`\n"
)


def files(repo: Path, changes: dict[str, str]) -> dict[str, str]:
    data = tomllib.loads(changes["pyproject.toml"])
    if not (repo / "AGENTS.md").exists():
        changes["AGENTS.md"] = _AGENTS
    if not any((repo / name).exists() for name in ("justfile", ".justfile", "Justfile")):
        changes["justfile"] = _JUSTFILE
    packages = sorted(p.parent.name for p in (repo / "src").glob("*/__init__.py"))
    if packages and "importlinter" not in toml_table(data, "tool") and not (repo / ".importlinter").exists():
        roots = json.dumps(packages)
        changes["pyproject.toml"] += (
            f"\n[tool.importlinter]\nroot_packages = {roots}\ninclude_external_packages = true\n\n[[tool.importlinter.contracts]]\n"
            'name = "no import cycles between siblings"\ntype = "acyclic_siblings"\n'
            f'ancestors = {roots}\nbroken_contract_guidance = "Move shared logic below its callers."\n'
        )
    changes = _sample(repo, changes, data, packages)
    if "importlinter" not in toml_table(data, "tool") and not (repo / ".importlinter").exists():
        for package in packages:
            if f"src/{package}/main.py" in changes:
                changes["pyproject.toml"] += (
                    '\n[[tool.importlinter.contracts]]\nname = "greeting logic has no web dependency"\ntype = "forbidden"\n'
                    f'source_modules = ["{package}.greetings.service"]\n'
                    f'forbidden_modules = ["{package}.greetings.routes", "starlette", "uvicorn"]\n'
                    'allow_indirect_imports = false\nbroken_contract_guidance = "Keep web imports in routes and main."\n'
                    '\n[[tool.importlinter.contracts]]\nname = "web framework stays at the boundary"\ntype = "protected"\n'
                    'protected_modules = ["starlette", "uvicorn"]\n'
                    f'allowed_importers = ["{package}.main", "{package}.greetings.routes"]\n'
                    'broken_contract_guidance = "Import the web framework only in main and routes."\n'
                    '\n[[tool.importlinter.contracts]]\nname = "greetings have no cycles"\ntype = "acyclic_siblings"\n'
                    f'ancestors = ["{package}.greetings"]\nbroken_contract_guidance = "Move logic into service."\n'
                )
    return changes


def _sample(repo: Path, changes: dict[str, str], data: dict[str, object], packages: list[str]) -> dict[str, str]:
    name = str(toml_table(data, "project").get("name", ""))
    for package in packages:
        source = f"src/{package}/__init__.py"
        held = (repo / source).read_text()
        greeting = json.dumps(f"Hello from {name}!")
        library = f'def hello() -> str:\n    return "Hello from {name}!"\n'
        service = f'def main() -> None:\n    print("Hello from {name}!")\n'
        if held not in {library, service} or (repo / "tests").exists():
            continue
        targets = {"tests/__init__.py", "tests/test_greetings.py"}
        if held == service:
            targets.update(
                f"src/{package}/{rel}" for rel in ("main.py", "greetings/__init__.py", "greetings/routes.py", "greetings/service.py")
            )
        if any((repo / target).exists() for target in targets):
            continue
        values = {"package": package, "greeting": greeting}
        changes["tests/__init__.py"] = ""
        if held == library:
            changes[source] = _SERVICE.format(**values)
            changes["tests/test_greetings.py"] = _LIBRARY_TEST.format(**values)
            continue
        changes[source] = ""
        changes[f"src/{package}/main.py"] = _MAIN.format(**values)
        changes[f"src/{package}/greetings/__init__.py"] = ""
        changes[f"src/{package}/greetings/routes.py"] = _ROUTES.format(**values)
        changes[f"src/{package}/greetings/service.py"] = _SERVICE.format(**values)
        changes["tests/test_greetings.py"] = _TEST.format(**values) + _HELP_TEST.format(
            command=next(iter(toml_table(data, "project", "scripts")), package)
        )
        changes["pyproject.toml"] = changes["pyproject.toml"].replace(f'"{package}:main"', f'"{package}.main:main"')
        dependencies = as_strs(toml_table(data, "project").get("dependencies", []))
        dependencies.extend(("starlette[full]>=1.11.2,<2", "uvicorn>=0.40,<1"))
        text = changes["pyproject.toml"]
        spans = toml_spans.Spans(text).ranges.get(("project", "dependencies"))
        if spans:
            start, end = spans[0]
            text = text[:start] + json.dumps(dependencies) + text[end:]
        else:
            text = toml_spans.add(text, ("project", "dependencies"), json.dumps(dependencies))
        changes["pyproject.toml"] = text
    return changes
