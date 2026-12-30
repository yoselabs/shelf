from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.tools.importlinter import Config
from python.blueprint.tests.apply_plan_support import audit_checks

from blueprint import status

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_PROJECT = '[project]\nname = "app"\nrequires-python = ">=3.12"\n'
_SESSION = '[tool.importlinter]\nroot_package = "app"\n'
_CONTRACT = (
    '[[tool.importlinter.contracts]]\nname = "domain stays inward"\ntype = "forbidden"\n'
    'source_modules = ["app.domain"]\nforbidden_modules = ["app.adapter"]\n'
)
_INI = "[importlinter]\nroot_package = app\n"
_INI_CONTRACT = (
    "[importlinter:contract:domain]\nname = domain stays inward\ntype = forbidden\n"
    "source_modules = app.domain\nforbidden_modules = app.adapter\n"
)
_RULE = '{ name: "domain", severity: "error", from: { path: "^src/domain" }, to: { path: "^src/adapter" } }'


def _row(repo: Repo, stack: str) -> tuple[Verdict, str]:
    with pytest.MonkeyPatch.context() as patch:
        audit_checks(patch, "stack.roles")
        row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == f"stack.{stack}.architecture")
    return row.verdict, row.evidence


@pytest.mark.parametrize("file", ["pyproject.toml", ".importlinter"])
def test_architecture_needs_a_contract_not_just_a_configured_executable(repo: Repo, file: str) -> None:
    repo.write("pyproject.toml", _PROJECT)
    repo.write("uv.lock", "")
    repo.write("justfile", "check:\n    lint-imports\n")
    session, contract = (_PROJECT + _SESSION, _CONTRACT) if file == "pyproject.toml" else (_INI, _INI_CONTRACT)
    repo.write(file, session)
    verdict, evidence = _row(repo, "python-uv")
    assert verdict is Verdict.NOT_SET_UP
    assert "contract" in evidence
    repo.write(file, session + contract)
    assert _row(repo, "python-uv")[0] is Verdict.PASSING


@pytest.mark.parametrize("suffix", ["cjs", "js", "mjs"])
@pytest.mark.parametrize(
    "config",
    ["{}", "{ forbidden: [] }", "{ forbidden: [{}] }", "{ forbidden: [{ severity: 'off', from: {}, to: {} }] }"],
)
def test_node_architecture_reports_a_missing_forbidden_rule(repo: Repo, suffix: str, config: str) -> None:
    repo.write("package.json", "{}")
    repo.write("justfile", "check:\n    depcruise src\n")
    export = "export default " if suffix == "mjs" else "module.exports = "
    repo.write(f".dependency-cruiser.{suffix}", export + config)
    verdict, evidence = _row(repo, "node")
    assert verdict is Verdict.NOT_SET_UP
    assert "forbidden" in evidence
    repo.write(f".dependency-cruiser.{suffix}", export + f"{{ forbidden: [{_RULE}] }}")
    assert _row(repo, "node")[0] is Verdict.PASSING


@pytest.mark.parametrize("preset", ["missing", "empty", "rule", "cycle"])
def test_node_architecture_establishes_inherited_rules(repo: Repo, preset: str) -> None:
    repo.write("package.json", '{"type": "module"}')
    repo.write("justfile", "check:\n    depcruise src\n")
    repo.write(".dependency-cruiser.js", 'export default { extends: "./preset.cjs" };')
    if preset != "missing":
        body = f"{{ forbidden: [{_RULE}] }}" if preset == "rule" else "{}"
        if preset == "cycle":
            body = '{ extends: "./.dependency-cruiser.js" }'
        repo.write("preset.cjs", "module.exports = " + body)
    assert _row(repo, "node")[0] is (Verdict.PASSING if preset == "rule" else Verdict.NOT_SET_UP)


@pytest.mark.parametrize(
    "contract", ['name = "empty"', 'name = "empty"\ntype = "forbidden"', 'name = "empty"\ntype = "layers"\nlayers = []']
)
def test_a_contract_without_a_restriction_does_not_count(repo: Repo, contract: str) -> None:
    repo.write("pyproject.toml", _PROJECT + _SESSION + f"[[tool.importlinter.contracts]]\n{contract}\n")
    repo.write("uv.lock", "")
    repo.write("justfile", "check:\n    lint-imports\n")
    assert _row(repo, "python-uv")[0] is Verdict.NOT_SET_UP


@pytest.mark.parametrize(
    "contract",
    [
        'type = "layers"\nlayers = ["app.domain | app.adapter"]',
        'type = "independence"\nmodules = ["app.*"]',
    ],
)
def test_app_specific_contracts_can_restrict_edges_with_one_expression(repo: Repo, contract: str) -> None:
    repo.write("pyproject.toml", _PROJECT + _SESSION + f'[[tool.importlinter.contracts]]\nname = "boundary"\n{contract}\n')
    repo.write("uv.lock", "")
    repo.write("justfile", "check:\n    lint-imports\n")
    assert _row(repo, "python-uv")[0] is Verdict.PASSING


def test_import_linter_uses_the_active_config_not_a_shadowed_contract(repo: Repo) -> None:
    repo.write("pyproject.toml", _PROJECT + _SESSION + _CONTRACT)
    repo.write("uv.lock", "")
    repo.write("justfile", "check:\n    lint-imports\n")
    repo.write(".importlinter", _INI)
    assert _row(repo, "python-uv")[0] is Verdict.NOT_SET_UP
    repo.write(".importlinter", _INI + _INI_CONTRACT)
    repo.write("setup.cfg", _INI)
    assert _row(repo, "python-uv")[0] is Verdict.NOT_SET_UP


@pytest.mark.parametrize("file", ["pyproject.toml", ".importlinter", "setup.cfg"])
@pytest.mark.parametrize("container", [True, False])
def test_unmapped_layers_are_only_information(repo: Repo, capsys: pytest.CaptureFixture[str], file: str, *, container: bool) -> None:
    repo.write("pyproject.toml", _PROJECT + _SESSION + _CONTRACT)
    repo.write("uv.lock", "")
    repo.write("justfile", "check:\n    lint-imports\n")
    prefix = "" if container else "app."
    layers = [f"{prefix}domain | {prefix}adapter", f"({prefix}optional)", f"{prefix}one : {prefix}two"]
    if file == "pyproject.toml":
        contract = '[[tool.importlinter.contracts]]\nname = "stack"\ntype = "layers"\n'
        contract += f'layers = {json.dumps(layers)}\nexhaustive_ignores = ["ignored"]\n'
        contract += 'containers = ["app"]\n' if container else ""
        config = _PROJECT + _SESSION + contract
    else:
        config = _INI + "[importlinter:contract:stack]\nname = stack\ntype = layers\nlayers =\n    "
        config += "\n    ".join(layers) + "\nexhaustive_ignores = ignored\n"
        config += "containers = app\n" if container else ""
    repo.write(file, config)
    for name in ("domain", "adapter", "optional", "one", "two", "ignored"):
        repo.write(f"src/app/{name}.py", "raise RuntimeError('must not import')\n")
    repo.write("src/app/__init__.py", "")
    baseline = run(repo.root, concern="stack", env=repo.env)
    before_code = status.command(repo.root, repo.env, audit=False, as_json_=True, concern="stack", write=False)
    before = json.loads(capsys.readouterr().out)
    repo.write("src/app/unmapped/__init__.py", "raise RuntimeError('must not import')\n")
    result = run(repo.root, concern="stack", env=repo.env)
    assert result.rows == baseline.rows
    notices = [n for n in result.notices if "unmapped direct modules" in n]
    assert notices == [f"{file}: layers `stack`: 1 unmapped direct modules: app.unmapped (information only)"]
    after_code = status.command(repo.root, repo.env, audit=False, as_json_=True, concern="stack", write=False)
    after = json.loads(capsys.readouterr().out)
    assert after_code == before_code
    assert after["state"] == before["state"]
    assert notices[0] in after["notices"]


@pytest.mark.parametrize("kind", ["layers", "forbidden", "acyclic_siblings"])
def test_layer_information_is_bounded_per_contract_and_container(tmp_path: Path, kind: str) -> None:
    contract: dict[str, object] = {"name": "stack", "type": kind, "containers": ["app", "other"], "layers": ["mapped"]}
    config = Config("pyproject.toml", {"root_packages": ["app", "other"]}, [contract])
    for package in ("app", "other"):
        for index in range(10):
            path = tmp_path / package / f"module{index}.py"
            path.parent.mkdir(exist_ok=True)
            path.write_text("raise RuntimeError('never import')\n", encoding="utf-8")
        (tmp_path / package / "mapped.py").write_text("", encoding="utf-8")
        (tmp_path / package / "__init__.py").write_text("", encoding="utf-8")
    notices = config.layer_notices(tmp_path)
    if kind == "layers":
        assert notices == (
            (
                "pyproject.toml: layers `stack`: 20 unmapped direct modules: "
                "app.module0, app.module1, app.module2, app.module3, app.module4, app.module5 and 14 more (information only)"
            ),
        )
    else:
        assert notices == ()


def test_a_disabled_inherited_forbidden_rule_does_not_count(repo: Repo) -> None:
    repo.write("package.json", "{}")
    repo.write("justfile", "check:\n    depcruise src\n")
    repo.write("preset.cjs", f"module.exports = {{ forbidden: [{_RULE}] }}")
    repo.write(
        ".dependency-cruiser.cjs",
        'module.exports = { extends: "./preset.cjs", forbidden: [{ name: "domain", severity: "off" }] };',
    )
    assert _row(repo, "node")[0] is Verdict.NOT_SET_UP


def test_a_rule_can_inherit_its_endpoints_and_override_its_severity(repo: Repo) -> None:
    repo.write("package.json", "{}")
    repo.write("justfile", "check:\n    depcruise src\n")
    repo.write("preset.cjs", f"module.exports = {{ forbidden: [{_RULE.replace('error', 'warn')}] }}")
    repo.write(
        ".dependency-cruiser.cjs",
        'module.exports = { extends: "./preset.cjs", forbidden: [{ name: "domain", severity: "error" }] };',
    )
    assert _row(repo, "node")[0] is Verdict.PASSING


def test_the_first_preset_wins_a_rule_attribute_conflict(repo: Repo) -> None:
    repo.write("package.json", "{}")
    repo.write("justfile", "check:\n    depcruise src\n")
    repo.write("first.cjs", f"module.exports = {{ forbidden: [{_RULE.replace('error', 'off')}] }}")
    repo.write("second.cjs", f"module.exports = {{ forbidden: [{_RULE}] }}")
    repo.write(".dependency-cruiser.cjs", 'module.exports = { extends: ["./first.cjs", "./second.cjs"] };')
    assert _row(repo, "node")[0] is Verdict.NOT_SET_UP


def test_rules_from_a_json_preset_can_be_established(repo: Repo) -> None:
    repo.write("package.json", "{}")
    repo.write("justfile", "check:\n    depcruise src\n")
    repo.write("preset.json", '{"forbidden": [{"name": "cycle", "severity": "error", "from": {}, "to": {"circular": true}}]}')
    repo.write(".dependency-cruiser.cjs", 'module.exports = { extends: "./preset.json" };')
    assert _row(repo, "node")[0] is Verdict.PASSING


def test_the_declared_boundary_rejects_a_real_forbidden_import(repo: Repo) -> None:
    repo.write("pyproject.toml", _PROJECT + _SESSION + _CONTRACT)
    repo.write("uv.lock", "")
    repo.write("justfile", "check:\n    lint-imports\n")
    repo.write("app/__init__.py", "")
    domain = repo.write("app/domain.py", "")
    repo.write("app/adapter.py", "")
    assert _row(repo, "python-uv")[0] is Verdict.PASSING
    command = ["lint-imports", "--no-cache"]
    env = {**repo.env, "PYTHONPATH": str(repo.root)}
    clean = subprocess.run(command, cwd=repo.root, env=env, capture_output=True, text=True, check=False)
    assert clean.returncode == 0, clean.stdout + clean.stderr
    domain.write_text("import app.adapter\n")
    broken = subprocess.run(command, cwd=repo.root, env=env, capture_output=True, text=True, check=False)
    assert broken.returncode != 0
    assert "app.domain" in broken.stdout
    assert "app.adapter" in broken.stdout
    assert "BROKEN" in broken.stdout
