from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.floor.judge import fixtures
from blueprint.model import Verdict
from blueprint.projects import discover
from blueprint.runner import run
from blueprint.stacks.node import node_lint
from stream_proc.testing import popen_from_run

from blueprint import (
    code_files,
    escape_scan,
    gate_member,
    gate_py,
    gate_shell,
    hidden_files,
    listing,
    sample_data,
    sample_imports,
    size,
    stdlib_shadow,
)

if TYPE_CHECKING:
    from blueprint.testing import Repo


@pytest.mark.parametrize(
    ("rel", "roots", "expected"),
    [
        ("evals/fixtures/evals/fixtures/x", (".", "evals/fixtures"), "evals/fixtures"),
        ("evals/fixtures/evals/fixtures/x", ("evals/fixtures", "."), "evals/fixtures/evals/fixtures"),
        ("app/tests/fixtures/x", (".", "app"), "app/tests/fixtures"),
        ("evals/a/fixtures/x", ("evals/a", "."), "evals/a/fixtures"),
        ("tests/fixtures/x", (".",), "tests/fixtures"),
        ("/tests/fixtures/x", (".",), None),
        ("/tests/fixtures/x", ("/",), "/tests/fixtures"),
        ("//tests/fixtures/x", ("/",), None),
        ("//tests/fixtures/x", ("//",), "//tests/fixtures"),
        ("./app//tests/fixtures/x/", ("./app//",), "app/tests/fixtures"),
        ("./evals//a/fixtures/", ("./",), "evals/a/fixtures"),
        ("app/../tests/fixtures/x", ("app/../",), "app/../tests/fixtures"),
        ("app/../tests/fixtures/x", (".",), None),
        ("../evals/a/../fixtures/x", ("../",), "../evals/a/../fixtures"),
        ("app/tests/fixtures/x", ("./app/", "app", "app//"), "app/tests/fixtures"),
        ("tests/fixtures", ("",), "tests/fixtures"),
        ("tests/fixtures/x", (), None),
    ],
)
def test_sample_positions_preserve_root_order_and_path_spelling(rel: str, roots: tuple[str, ...], expected: str | None) -> None:
    assert sample_data.position(rel, roots) == expected


@pytest.mark.parametrize(
    ("path", "sample"),
    [
        ("tests/fixtures/sample.py", True),
        ("evals/a/b/fixtures/sample.py", True),
        ("src/x/fixtures/sample.py", False),
        ("tests/unit/fixtures/sample.py", False),
        ("src/testdata/sample.py", True),
        ("src/__snapshots__/sample.py", True),
    ],
)
def test_sample_data_is_identified_by_position(path: str, *, sample: bool) -> None:
    assert code_files.is_fixture(path) is sample


def test_workspace_members_have_their_own_sample_positions(repo: Repo) -> None:
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    repo.write("packages/app/pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    paths = ["packages/app/tests/fixtures/x.py", "packages/app/evals/a/fixtures/x.py", "src/x/fixtures/x.py"]
    for path in paths:
        repo.write(path, "")
    assert code_files.laid_out(paths, repo.root) == [paths[-1]]


def test_sample_manifests_do_not_create_projects_but_source_fixtures_do(repo: Repo) -> None:
    for folder in ("", "fixtures/", "tests/fixtures/", "evals/fixtures/"):
        repo.write(f"{folder}pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    assert {p.folder for p in discover(repo.root)} == {".", "fixtures"}


@pytest.mark.parametrize(
    "statement",
    [
        "import tests.fixtures.sample\n",
        "try:\n    pass\nexcept ValueError, TypeError:\n    import tests.fixtures.sample\n",
        "from tests.fixtures import (sample as example,)\n",
        "from .fixtures.sample import value\n",
        'import importlib\nimportlib.import_module("tests.fixtures.sample")\n',
    ],
)
@pytest.mark.parametrize("manifest", ["pyproject.toml", "backend/pyproject.toml"])
def test_importing_sample_code_fails(repo: Repo, statement: str, manifest: str) -> None:
    repo.write(manifest, '[project]\nname = "app"\nversion = "0"\n')
    repo.write("tests/test_app.py", statement)
    repo.write("tests/fixtures/sample.py", "value = 1\n")
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.FAILING
    assert "tests/test_app.py" in row.evidence
    assert "tests/fixtures" in row.evidence


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("tests.fixtures.sample", ["tests/fixtures/sample.py"]),
        ("fixtures.sample", ["tests/fixtures/sample.py"]),
        (".fixtures.sample", ["tests/fixtures/sample.py"]),
        ("..tests.fixtures.sample", ["tests/fixtures/sample.py"]),
        ("tests.fixtures", ["tests/fixtures", "tests/fixtures/__init__.py"]),
        ("tests/fixtures/sample", ["tests/fixtures/sample.py"]),
        ("tests..fixtures.sample", ["tests/fixtures/sample.py"]),
        ("pathlib", []),
    ],
)
def test_import_filter_preserves_matching_targets_and_order(name: str, expected: list[str]) -> None:
    targets = {"tests/fixtures/sample.py", "tests/fixtures", "tests/fixtures/__init__.py"}
    found = sample_imports.references("tests/test_app.py", f'__import__("{name}")\n', (".",), sample_imports.module_suffixes(targets))
    assert [(target, line) for target, line in found if target in targets] == [(target, 1) for target in expected]


def test_unrelated_imports_do_not_expand_targets() -> None:
    suffixes = sample_imports.module_suffixes({"tests/fixtures/sample.py"})
    assert list(sample_imports.references("app.py", "import pathlib\n", (".",), suffixes)) == []


@pytest.mark.parametrize("name", ["conftest.py", "__init__.py"])
def test_a_sample_folder_cannot_be_collected_or_imported(repo: Repo, name: str) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    repo.write(f"tests/fixtures/{name}", "")
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.FAILING
    assert f"tests/fixtures/{name}" in row.evidence


def test_a_sample_repo_can_be_run_by_path_and_keep_its_packages(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    repo.write("evals/a/fixtures/sample/src/app/__init__.py", "")
    repo.write("evals/a/fixtures/sample/tests/conftest.py", "")
    repo.write("evals/run.py", 'import subprocess\nsubprocess.run(["python", "evals/a/fixtures/sample/main.py"], check=True)\n')
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.PASSING


def test_sample_only_exclusions_need_no_allow_entry_and_old_entries_are_redundant(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n[tool.ruff]\nextend-exclude = ["evals/*"]\n')
    repo.write("evals/a/fixtures/sample.py", "")
    assert hidden_files.found(repo.root) == []
    repo.write(hidden_files.ALLOW_FILE, '[allow]\n"evals/*" = "sample data"\n')
    assert hidden_files.redundant(repo.root) == frozenset({"evals/*"})
    repo.write("evals/run.py", "")
    assert hidden_files.redundant(repo.root) == frozenset()
    assert any(h.subject == "evals/*" for h in hidden_files.found(repo.root))


@pytest.mark.parametrize(
    "statement",
    [
        'import { value } from "./fixtures/sample.js";\n',
        'export { value } from "./fixtures/sample.js";\n',
        'const sample = require("./fixtures/sample.js");\n',
        'const sample = import("./fixtures/sample.js");\n',
    ],
)
def test_node_imports_cannot_cross_into_sample_data(repo: Repo, statement: str) -> None:
    repo.write("frontend/package.json", '{"name":"app"}\n')
    repo.write("frontend/tests/test_app.ts", statement)
    repo.write("frontend/tests/fixtures/sample.ts", "export const value = 1;\n")
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.FAILING
    assert "frontend/tests/fixtures/sample.ts" in row.evidence


def test_reading_data_and_importing_a_helper_named_fixtures_is_allowed(repo: Repo) -> None:
    repo.write("package.json", '{"name":"app"}\n')
    repo.write("tests/fixtures/value.json", "{}\n")
    repo.write("tests/support/fixtures.mjs", "export const value = \"import data from '../fixtures/value.json'\";\n")
    repo.write(
        "tests/test_app.mjs",
        'import { value } from "./support/fixtures.mjs";\n'
        'const data = new URL("./fixtures/value.json", import.meta.url);\n'
        '// import data from "./fixtures/value.json";\n',
    )
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.PASSING


def test_sample_configs_need_no_detection_exception_but_source_fixtures_are_code(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    for folder in ("tests/fixtures", "evals/a/fixtures", "src/x/fixtures", "skills/_fixtures"):
        repo.write(f"{folder}/pyproject.toml", "[tool.ruff]\nline-length = 80\n")
    assert fixtures(repo.root) == ("evals/a/fixtures", "tests/fixtures")


def test_a_project_without_evals_needs_no_new_folder(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    repo.write("src/app.py", "value = 1\n")
    row = next(r for r in run(repo.root, concern="layout", env=repo.env).rows if r.id == "layout.sample-data")
    assert row.verdict is Verdict.PASSING
    assert not (repo.root / "evals").exists()


def test_only_repository_and_manifest_roots_create_sample_positions(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    paths = ["backend/tests/fixtures/x.py", "scratch/tests/fixtures/x.py", "tests/fixtures/x.py"]
    assert code_files.laid_out(paths, repo.root) == [paths[1]]


@pytest.mark.parametrize("root", ["", "backend/"])
@pytest.mark.parametrize("position", ["tests/fixtures", "evals/case/fixtures"])
@pytest.mark.parametrize("judge", ["size", "shadow", "escapes", "spell", "member-spell", "shell"])
def test_remaining_judges_skip_only_frozen_evidence(repo: Repo, root: str, position: str, judge: str) -> None:
    repo.write(root + "pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    bodies = {
        "size": ("bad.py", "value = 1\n" * 4),
        "shadow": ("scripts/queue.py", "value = 1\n"),
        "escapes": ("bad.py", "value = 1  # noqa: F821\n"),
        "spell": ("bad.md", "re" + "cie" + "ve\n"),
        "member-spell": ("bad.md", "re" + "cie" + "ve\n"),
        "shell": ("bad.sh", "#!/bin/sh\necho $1\n"),
    }
    name, body = bodies[judge]
    frozen = f"{root}{position}/{name}"
    real = f"{root}src/{name}"
    repo.write(frozen, body)

    def check() -> bool:
        match judge:
            case "size":
                paths = [frozen, *([real] if (repo.root / real).exists() else [])]
                return bool(size.problems(repo.root, paths, dict.fromkeys(size.KEYS, 2)))
            case "shadow":
                return bool(stdlib_shadow.shadows(repo.root, listing.tracked_python(repo.root)))
            case "escapes":
                return bool(escape_scan.measure(repo.root))
            case "spell":
                return bool(gate_py.spell(repo.root))
            case "member-spell":
                return bool(gate_member.lint(repo.root, root.rstrip("/") or ".", changed=False))
            case _:
                return bool(gate_shell.shellcheck(repo.root, repo.env, whole=True))

    assert not check()
    repo.write(real, body)
    assert check()


@pytest.mark.parametrize("folder", [".", "backend"])
@pytest.mark.parametrize("position", ["tests/fixtures", "evals/case/fixtures"])
def test_dependency_judge_skips_frozen_imports(repo: Repo, folder: str, position: str) -> None:
    repo.write(f"{folder}/pyproject.toml", '[project]\nname = "app"\nversion = "0"\ndependencies = []\n')
    repo.write(f"{folder}/{position}/bad.py", "import frozen_missing_dependency\n")
    where = repo.root / folder
    assert gate_py.deptry(where, ["."]) == 0
    repo.write(f"{folder}/src/bad.py", "import frozen_missing_dependency\n")
    assert gate_py.deptry(where, ["."]) != 0


def test_dependency_excludes_preserve_project_settings(repo: Repo) -> None:
    repo.write(
        "pyproject.toml",
        '[project]\nname = "app"\nversion = "0"\ndependencies = []\n[tool.deptry]\nextend_exclude = ["generated"]\n',
    )
    repo.write("tests/fixtures/bad.py", "import frozen_missing_dependency\n")
    repo.write("generated/bad.py", "import frozen_missing_dependency\n")
    repo.write("src/good.py", "value = 1\n")
    assert gate_py.deptry(repo.root, ["."]) == 0
    repo.write("src/bad.py", "import frozen_missing_dependency\n")
    assert gate_py.deptry(repo.root, ["."]) != 0


@pytest.mark.parametrize("judge", ["spell", "member-spell", "shell", "deptry", "biome", "tsc", "loose-tsc"])
def test_empty_judge_inputs_never_launch_a_tool(repo: Repo, monkeypatch: pytest.MonkeyPatch, judge: str) -> None:
    real_process = subprocess.run

    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
        assert argv[0] == "git"
        if kwargs.get("text"):
            return real_process(argv, cwd=str(kwargs["cwd"]), capture_output=True, text=True, check=False, timeout=120)
        return real_process(argv, cwd=str(kwargs["cwd"]), capture_output=True, check=False, timeout=120)

    monkeypatch.setattr(subprocess, "run", process)

    def process_text(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
        return process(argv, **{**kwargs, "text": True})

    monkeypatch.setattr(subprocess, "Popen", popen_from_run(process_text))
    match judge:
        case "spell":
            assert gate_py.spell(repo.root) == 0
        case "member-spell":
            assert gate_member.lint(repo.root, "backend", changed=False) == 0
        case "shell":
            assert gate_shell.shellcheck(repo.root, repo.env, whole=True) == 0
        case "deptry":
            assert gate_py.deptry(repo.root, ["."]) == 0
        case "biome":
            assert not node_lint.biome(repo.root, repo.root, ["biome"], []).lines
        case "tsc":
            assert not node_lint.tsc(repo.root, repo.root).lines
        case _:
            assert node_lint.loose_tsc(repo.root, []) is None


def _node_output(
    argv: list[str], where: Path, judge: str, paths: tuple[Path, Path], *, configured: bool
) -> subprocess.CompletedProcess[str]:
    frozen, real = paths
    if judge == "biome":
        assert argv[-1] == "."
        written = Path(next(arg.removeprefix("--config-path=") for arg in argv if arg.startswith("--config-path=")))
        config = json.loads(written.read_text(encoding="utf-8"))
        assert config.get("extends") == ([str(where / "biome.json")] if configured else None)
        assert config["files"]["includes"][0] == ("..." if configured else "**")
        assert f"!!{frozen.relative_to(where).parent.as_posix()}/**" in config["files"]["includes"]
        assert config["files"]["includes"][-1] == f"!!{written.name}"
        targets = [str(real.relative_to(where))] if real.exists() else []
        diagnostics = [{"category": "format", "message": "generated config", "location": {"path": str(written)}}]
        diagnostics += [{"category": "lint/test", "message": "bad", "location": {"path": path}} for path in targets]
        return subprocess.CompletedProcess(argv, 1, json.dumps({"diagnostics": diagnostics}), "")
    if judge == "tsc":
        assert argv == ["pnpm", "exec", "tsc", "--noEmit", "--pretty", "false", "--project", str(where / "tsconfig.json")]
        targets = [str(p.relative_to(where)) for p in (frozen, real) if p.exists()]
    elif "-p" in argv:
        config = json.loads(Path(argv[argv.index("-p") + 1]).read_text(encoding="utf-8"))
        targets = config.get("files", [])
    else:
        targets = argv
    bad = [p for p in targets if str(p).endswith("bad.ts")]
    if judge != "tsc":
        assert all("fixtures" not in p for p in bad)
    if not bad:
        return subprocess.CompletedProcess(argv, 0, "", "")
    output = "".join(f"{path}(1,1): error TS2322: wrong\n" for path in bad)
    return subprocess.CompletedProcess(argv, 1, output, "")


@pytest.mark.parametrize("layout", [(".", False), (".", True), ("frontend", False), ("frontend", True)])
@pytest.mark.parametrize("position", ["tests/fixtures", "evals/case/fixtures"])
@pytest.mark.parametrize("judge", ["biome", "tsc", "loose-tsc"])
def test_node_judges_skip_frozen_evidence(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, layout: tuple[str, bool], position: str, judge: str
) -> None:
    folder, configured = layout
    repo.write(f"{folder}/package.json", '{"name":"app"}')
    repo.write(f"{folder}/tsconfig.json", '{"compilerOptions":{"strict":true}}')
    if configured:
        repo.write(f"{folder}/biome.json", '{"files":{"includes":["src/**","tests/**","!src/ignored.ts"]}}')
    repo.write(f"{folder}/README.md", "documentation\n")
    repo.write(f"{folder}/image.svg", "<svg/>\n")
    repo.write(f"{folder}/src/ignored.ts", "excluded by biome\n")
    frozen = f"{folder}/{position}/bad.ts"
    real = f"{folder}/src/bad.ts"
    repo.write(frozen, 'const value: number = "wrong";\n')
    real_process = subprocess.run

    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if argv[0] not in {"pnpm", "biome", "tsc"}:
            return real_process(argv, cwd=str(kwargs["cwd"]), capture_output=True, text=True, check=False, timeout=120)
        return _node_output(argv, Path(str(kwargs["cwd"])), judge, (repo.root / frozen, repo.root / real), configured=configured)

    monkeypatch.setattr(subprocess, "run", process)

    def process_text(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
        return process(argv, **{**kwargs, "text": True})

    monkeypatch.setattr(subprocess, "Popen", popen_from_run(process_text))
    files = [frozen]

    def check() -> bool:
        match judge:
            case "biome":
                found = node_lint.folder_biome(repo.root, repo.root / folder)
            case "tsc":
                found = node_lint.tsc(repo.root, repo.root / folder)
            case _:
                found = node_lint.loose_tsc(repo.root, files)
        return bool(found and (found.failed or found.lines))

    assert not check()
    repo.write(real, 'const value: number = "wrong";\n')
    files.append(real)
    assert check()


def _unchanged_commands(where: Path, *, configured: bool) -> dict[str, list[str]]:
    spell_targets = ["src", "README.md"] if configured else ["."]
    return {
        "spell": [sys.executable, "-m", "codespell_lib", *spell_targets],
        "member-spell": [sys.executable, "-m", "codespell_lib", *(["src", "src"] if configured else ["src"])],
        "root-member-spell": [
            sys.executable,
            "-m",
            "codespell_lib",
            *spell_targets,
            *(["."] * (not configured)),
        ],
        "deptry": ["deptry", ".", "--ignore", "DEP003"],
        "biome": ["pnpm", "exec", "biome", "ci", "--colors=off", "--reporter=json", "--max-diagnostics=none", "."],
        "tsc": ["pnpm", "exec", "tsc", "--noEmit", "--pretty", "false", "--project", str(where / "tsconfig.json")],
    }


@pytest.mark.parametrize("folder", [".", "backend"])
@pytest.mark.parametrize("judge", ["spell", "member-spell", "root-member-spell", "deptry", "biome", "tsc"])
@pytest.mark.parametrize("configured", [False, True])
def test_without_frozen_inputs_tool_commands_are_unchanged(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, folder: str, judge: str, *, configured: bool
) -> None:
    manifest = '[project]\nname = "app"\nversion = "0"\n[tool.deptry]\nextend_exclude = ["generated"]\n'
    if configured:
        manifest += '[tool.blueprint.gate]\nspell-paths = ["src", "README.md"]\n'
    repo.write(f"{folder}/pyproject.toml", manifest)
    repo.write(f"{folder}/package.json", '{"name":"app"}')
    repo.write(f"{folder}/src/app.py", "value = 1\n")
    repo.write(f"{folder}/src/app.ts", "export const value = 1;\n")
    repo.write(f"{folder}/tsconfig.json", '{"compilerOptions":{"strict":true}}')
    repo.write(f"{folder}/README.md", "spelling\n")
    if folder != ".":
        repo.write("tests/fixtures/outside.md", "bad\n")
    real_process = subprocess.run
    commands: list[list[str]] = []

    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
        if argv[0] == "git" and not kwargs.get("text"):
            return real_process(argv, cwd=str(kwargs["cwd"]), capture_output=True, check=False, timeout=120)
        if argv[0] == "git":
            return real_process(argv, cwd=str(kwargs["cwd"]), capture_output=True, text=True, check=False, timeout=120)
        if "codespell_lib" in argv or judge not in {"member-spell", "root-member-spell"}:
            commands.append(argv)
        if not kwargs.get("text"):
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        if "--json=stream" in argv:
            return subprocess.CompletedProcess(argv, 0, "", "")
        return subprocess.CompletedProcess(argv, 0, '{"diagnostics": []}' if judge == "biome" else "[]", "")

    monkeypatch.setattr(subprocess, "run", process)

    def process_text(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
        return process(argv, **{**kwargs, "text": True})

    where = repo.root / folder
    monkeypatch.setattr(subprocess, "Popen", popen_from_run(process_text))
    checks = {
        "spell": lambda: gate_py.spell(where),
        "member-spell": lambda: gate_member.lint(where, "src", changed=False),
        "root-member-spell": lambda: gate_member.lint(where, ".", changed=False),
        "deptry": lambda: gate_py.deptry(where, [".", "--ignore", "DEP003"]),
        "biome": lambda: node_lint.folder_biome(repo.root, where).failed,
        "tsc": lambda: node_lint.tsc(repo.root, where).failed,
    }
    assert not checks[judge]()
    assert commands == [_unchanged_commands(where, configured=configured)[judge]]
