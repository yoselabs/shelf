"""docs/agents/ is blueprint's: `blueprint gate render` writes every file the AGENTS.md block links, `render --check` fails on drift.

Placeholders come from `[agents]` in .config/blueprint.toml; a hand-written copy is never overwritten (shelf-m9xf.2).
"""

from __future__ import annotations

import json
import os
import runpy
import shutil
import sys
from typing import TYPE_CHECKING

import pytest
from blueprint import agents_docs, plan, render, report, runner, template
from blueprint.__main__ import main

from packages.blueprint.tests.agents_docs_support import END, LEGACY_HEADER, VALUES
from packages.blueprint.tests.agents_docs_support import agent_repo as _repo
from packages.blueprint.tests.apply_support import apply_plan

if TYPE_CHECKING:
    from importlib.machinery import ModuleSpec
    from pathlib import Path


def _reported(root: Path, command: tuple[str, ...]) -> str:
    """What the removed `blueprint check`/`plan` printed, from the report functions they called."""
    result = runner.run(root)
    json_ = "--json" in command
    if command[0] == "plan":
        return plan.as_json(result) if json_ else plan.text(result)
    if json_:
        return report.as_json(result)
    return report.gate(result) if "--brief" in command else report.markdown(result)


@pytest.mark.parametrize("unavailable", ["package", "block", "doc", "manifest", "invalid", "utf8", "available", "off"])
@pytest.mark.parametrize("command", [("check",), ("check", "--brief"), ("check", "--json"), ("plan",), ("plan", "--json")])
def test_check_and_plan_name_unavailable_agent_templates_without_changing_verdicts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    unavailable: str,
    command: tuple[str, ...],
) -> None:
    """shelf-nbmm.21: the audit and plan retain the exact template diagnostic, with no new checkpoint."""
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root, values=VALUES + "\n[plugins]\nbeads = false\n")
    baseline = runner.run(root)
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    if unavailable in {"block", "doc", "manifest"}:
        (folder / {"block": "agents-md-block.md", "doc": "agents/gate.md", "manifest": "agent-docs.toml"}[unavailable]).unlink()
    elif unavailable in {"invalid", "utf8"}:
        (folder / "agent-docs.toml").write_bytes(b"required = [\n" if unavailable == "invalid" else b"\xff")
    if unavailable == "off":
        (root / "AGENTS.md").write_text("# Instructions\n")
    monkeypatch.setattr(template, "templates_dir", lambda: None if unavailable in {"package", "off"} else folder)
    expected = ""
    if unavailable not in {"available", "off"}:
        with pytest.raises(ModuleNotFoundError) as stopped:
            agents_docs.require_templates(root)
        expected = str(stopped.value)
    result = runner.run(root)
    assert result.rows == baseline.rows
    assert result.exit_code == baseline.exit_code
    assert result.set_hash == baseline.set_hash
    output = _reported(root, command)
    existing = next(n for n in baseline.notices if n.startswith("plugin `beads` is not asked:"))
    if "--json" in command:
        assert json.loads(output)["notices"].count(existing) == 1
    else:
        assert output.count(existing) == 1
    if expected:
        # JSON escapes newlines and quotes in parser diagnostics; decode it before comparing.
        if "--json" in command:
            assert json.loads(output)["notices"].count(expected) == 1
        else:
            assert output.count(expected) == 1
    else:
        assert "agent-doc templates unavailable:" not in output


@pytest.mark.parametrize("command", [("check",), ("check", "--json"), ("check", "--brief"), ("plan",), ("plan", "--json")])
@pytest.mark.parametrize("unreadable", ["utf-8", "permission", "directory"])
def test_check_and_plan_do_not_crash_on_unreadable_agents(tmp_path: Path, command: tuple[str, ...], unreadable: str) -> None:
    """shelf-nbmm.21: template notices cannot bypass the checkpoint crash guard."""
    if unreadable == "permission" and os.geteuid() == 0:
        pytest.skip("root can read files with no read permission")
    root = _repo(tmp_path)
    agents = root / "AGENTS.md"
    mode = agents.stat().st_mode
    if unreadable == "utf-8":
        agents.write_bytes(b"\xff")
    elif unreadable == "directory":
        agents.unlink()
        agents.mkdir()
    else:
        agents.chmod(0)
    try:
        result = runner.run(root)
        assert result.rows
        reasons = {"utf-8": "invalid UTF-8", "permission": "Permission denied", "directory": "Is a directory"}
        notice = f"cannot read AGENTS.md: {reasons[unreadable]}"
        assert result.notices.count(notice) == 1
        output = _reported(root, command)
        if "--json" in command:
            assert json.loads(output)["notices"].count(notice) == 1
        else:
            assert output.count(notice) == 1
        assert "Traceback" not in output
    finally:
        agents.chmod(mode)


def test_unreadable_manifest_raises_the_template_diagnostic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """shelf-nbmm.21: template callers receive the same diagnostic for manifest read errors."""
    if os.geteuid() == 0:
        pytest.skip("root can read files with no read permission")
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    monkeypatch.setattr(template, "templates_dir", lambda: folder)
    manifest = folder / "agent-docs.toml"
    mode = manifest.stat().st_mode
    manifest.chmod(0)
    try:
        with pytest.raises(ModuleNotFoundError) as stopped:
            agents_docs.require_templates(root)
        assert str(stopped.value) == "agent-doc templates unavailable: unreadable manifest agent-docs.toml: Permission denied"
    finally:
        manifest.chmod(mode)


@pytest.mark.parametrize("command", [("check",), ("check", "--brief"), ("check", "--json"), ("plan", "--json")])
@pytest.mark.parametrize("broken", ["agents-md-block.md", "agents"])
def test_template_read_failures_name_templates_in_reports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: tuple[str, ...],
    broken: str,
) -> None:
    """shelf-nbmm.32: template failures must not be attributed to the repo's AGENTS.md."""
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    baseline = runner.run(root)
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    if broken == "agents-md-block.md":
        (folder / broken).write_bytes(b"\xff")
    else:
        shutil.rmtree(folder / broken)
        (folder / broken).write_text("not a directory\n")
    monkeypatch.setattr(template, "templates_dir", lambda: folder)
    result = runner.run(root)
    assert result.problems == baseline.problems
    assert result.exit_code == baseline.exit_code
    output = _reported(root, command)
    output = str(json.loads(output)["notices"]) if "--json" in command else output
    assert "agent-doc templates unavailable:" in output
    assert broken in output
    assert "cannot read AGENTS.md" not in output
    assert "Traceback" not in output


@pytest.mark.parametrize("command", ["render", "init"])
@pytest.mark.parametrize("missing", ["agents/python.md", "agents-md-block.md"])
def test_fresh_repo_missing_templates_refuses_before_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: str, missing: str
) -> None:
    """shelf-nbmm.23: no previous block links are needed to detect an incomplete template set."""
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    (folder / missing).unlink()
    monkeypatch.setattr(template, "templates_dir", lambda: folder)
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    directories = {p.relative_to(root) for p in root.rglob("*") if p.is_dir()}
    code = apply_plan(root, {"PATH": ""}, hooks=False, beads=False) if command == "init" else main(["gate", "render", "--repo", str(root)])
    assert code == 2
    assert missing in capsys.readouterr().err
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert {p.relative_to(root) for p in root.rglob("*") if p.is_dir()} == directories


@pytest.mark.parametrize("command", ["render", "init"])
@pytest.mark.parametrize("unavailable", ["absent", "import-error"])
def test_missing_templates_refuse_commands_before_any_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: str, unavailable: str
) -> None:
    """shelf-nbmm.1: unavailable any-knowledge must never turn the render set into a deletion plan."""
    root = _repo(tmp_path)
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    render.write(root)
    (root / "justfile").write_text("# keep this gate\n")
    (root / "docs/agents/old.md").write_text(LEGACY_HEADER + "owner's edits\n")
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    directories = {p.relative_to(root) for p in root.rglob("*") if p.is_dir()}

    def find_spec(name: str) -> None:
        assert name == "any_knowledge"
        if unavailable == "import-error":
            message = "any_knowledge"
            raise ModuleNotFoundError(message)

    monkeypatch.setattr(template.importlib.util, "find_spec", find_spec)
    try:
        code = (
            apply_plan(root, {"PATH": ""}, hooks=False, beads=False) if command == "init" else main(["gate", "render", "--repo", str(root)])
        )
    except SystemExit as exc:
        code = exc.code
    evidence = code if isinstance(code, str) else capsys.readouterr().err
    assert "any-knowledge" in evidence
    assert "uv sync" in evidence
    assert "uv run" in evidence
    assert code != 0
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert {p.relative_to(root) for p in root.rglob("*") if p.is_dir()} == directories


@pytest.mark.parametrize("unavailable", ["absent", "import-error"])
def test_missing_templates_check_reports_unavailability_without_stale_docs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], unavailable: str
) -> None:
    root = _repo(tmp_path)
    render.write(root)
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    original_find_spec = template.importlib.util.find_spec

    def find_spec(name: str) -> ModuleSpec | None:
        if name != "any_knowledge":
            return original_find_spec(name)
        if unavailable == "import-error":
            message = "any_knowledge"
            raise ModuleNotFoundError(message)
        return None

    monkeypatch.setattr(template.importlib.util, "find_spec", find_spec)
    monkeypatch.setattr(sys, "argv", ["blueprint", "gate", "render", "--repo", str(root), "--check"])
    monkeypatch.delitem(sys.modules, "blueprint.__main__")
    with pytest.raises(SystemExit) as stopped:
        runpy.run_module("blueprint", run_name="__main__")
    assert stopped.value.code == 2
    evidence = capsys.readouterr().err
    assert "templates unavailable" in evidence
    assert "no longer rendered" not in evidence
    assert "uv add" not in evidence
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("missing", ["agents/gate.md", "agents/python.md", "agents/unknown.md", "agents-md-block.md", "agent-docs.toml"])
@pytest.mark.parametrize("command", ["render", "init", "docs", "cli", "check"])
def test_incomplete_templates_fail_before_any_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], missing: str, command: str
) -> None:
    """shelf-nbmm.1, shelf-nbmm.25: missing required or unknown templates cannot leave a partial gate."""
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    render.write(root)
    (root / "justfile").write_text("# keep this gate\n")
    (root / ".config/blueprint/base.just").unlink()
    (root / "docs/agents/old.md").write_text(LEGACY_HEADER + "stale\n")
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    if missing == "agents/unknown.md":
        block = root / "AGENTS.md"
        block.write_text(block.read_text().replace(END, f"[unknown](docs/agents/unknown.md)\n{END}"))
        (root / "docs/agents/unknown.md").write_text(LEGACY_HEADER + "keep\n")
    else:
        (folder / missing).unlink()
    monkeypatch.setattr(template, "templates_dir", lambda: folder)
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    directories = {p.relative_to(root) for p in root.rglob("*") if p.is_dir()}

    if command == "init":
        assert apply_plan(root, {"PATH": ""}, hooks=False, beads=False) == 2
        message = capsys.readouterr().err
    elif command == "cli":
        assert main(["gate", "render", "--repo", str(root)]) == 2
        message = capsys.readouterr().err
    elif command == "check":
        assert render.check(root) == 2
        message = capsys.readouterr().err
        assert "no longer rendered" not in message
    else:
        with pytest.raises(ModuleNotFoundError) as stopped:
            (render.write if command == "render" else agents_docs.write)(root)
        message = str(stopped.value)
    assert missing in message
    assert "uv sync --locked" in message
    assert "uv run blueprint" in message
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert {p.relative_to(root) for p in root.rglob("*") if p.is_dir()} == directories


@pytest.mark.parametrize("command", ["render", "init"])
@pytest.mark.parametrize(
    ("manifest", "problem"),
    [
        (b"\xff", "invalid UTF-8"),
        ("required = [\n", "invalid TOML"),
        ("required = []\n", "missing `retired`"),
        ("retired = []\n", "missing `required`"),
        ("required = []\nretired = {gate = false}\n", "`retired` must be an array of strings"),
        ("required = {gate = false}\nretired = []\n", "`required` must be an array of strings"),
        ("required = [1]\nretired = []\n", "`required` must be an array of strings"),
        ("required = []\nretired = [false]\n", "`retired` must be an array of strings"),
        ('required = ["gate", "gate"]\nretired = []\n', "`required` must contain unique strings"),
        ('required = []\nretired = ["gate", "gate"]\n', "`retired` must contain unique strings"),
        ('required = ["gate"]\nretired = ["gate"]\n', "required and retired must be disjoint"),
    ],
)
def test_invalid_manifest_refuses_commands_before_any_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *,
    command: str,
    manifest: str | bytes,
    problem: str,
) -> None:
    """shelf-nbmm.25, shelf-nbmm.27: a malformed manifest cannot authorize writes or retirement of generated docs."""
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    render.write(root)
    (root / ".config/blueprint/base.just").unlink()
    (root / "docs/agents/old.md").write_text(LEGACY_HEADER + "keep\n")
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    (folder / "agent-docs.toml").write_bytes(manifest.encode("utf-8") if isinstance(manifest, str) else manifest)
    monkeypatch.setattr(template, "templates_dir", lambda: folder)
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    directories = {p.relative_to(root) for p in root.rglob("*") if p.is_dir()}

    code = apply_plan(root, {"PATH": ""}, hooks=False, beads=False) if command == "init" else main(["gate", "render", "--repo", str(root)])
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert {p.relative_to(root) for p in root.rglob("*") if p.is_dir()} == directories
    assert code == 2
    message = capsys.readouterr().err
    kind = "unreadable" if isinstance(manifest, bytes) else "invalid"
    assert f"agent-doc templates unavailable: {kind} manifest agent-docs.toml:" in message
    assert str(folder) not in message
    assert "agent-docs.toml" in message
    assert problem in message


def test_render_library_preserves_missing_templates_exception(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path)
    monkeypatch.setattr(template, "templates_dir", lambda: None)
    with pytest.raises(ModuleNotFoundError, match="templates unavailable"):
        render.write(root)


def test_render_cli_reports_missing_templates_with_exit_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    monkeypatch.setattr(template, "templates_dir", lambda: None)
    assert main(["gate", "render", "--repo", str(root)]) == 2
    assert template.UNAVAILABLE in capsys.readouterr().err


@pytest.mark.parametrize("command", ["render", "render-check", "init", "check"])
@pytest.mark.parametrize("problem", ["utf8", "permission"])
def test_linked_template_read_failure_preserves_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: str, problem: str
) -> None:
    if problem == "permission" and os.geteuid() == 0:
        pytest.skip("root bypasses file permissions")
    root = tmp_path / "repo"
    root.mkdir()
    (root / "AGENTS.md").write_text("<!-- blueprint:begin -->\n<!-- blueprint:end -->\n")
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    baseline = runner.run(root)
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    source = folder / "agents/gate.md"
    source.write_bytes(b"\xff" if problem == "utf8" else b"rule\n")
    mode = source.stat().st_mode
    if problem == "permission":
        source.chmod(0)
    monkeypatch.setattr(template, "templates_dir", lambda: folder)
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    directories = {p.relative_to(root) for p in root.rglob("*") if p.is_dir()}
    try:
        if command == "init":
            code = apply_plan(root, {"PATH": ""}, hooks=False, beads=False)
        elif command == "check":
            checked = runner.run(root)
            code = checked.exit_code
            sys.stdout.write(report.as_json(checked))
        else:
            code = main(["gate", "render", "--repo", str(root), *(["--check"] if command == "render-check" else [])])
        assert code == (baseline.exit_code if command == "check" else 2)
        captured = capsys.readouterr()
        message = captured.out + captured.err
        assert "agent-doc templates unavailable: cannot read agents/gate.md" in message
        assert "invalid UTF-8" in message if problem == "utf8" else "ermission denied" in message
        assert "AGENTS.md: agent-doc templates unavailable" not in message
        assert "Traceback" not in message
    finally:
        source.chmod(mode)
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert {p.relative_to(root) for p in root.rglob("*") if p.is_dir()} == directories


@pytest.mark.parametrize("command", ["render", "init"])
def test_previously_linked_stack_template_outside_required_manifest_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "AGENTS.md").write_text("<!-- blueprint:begin -->\n<!-- blueprint:end -->\n")
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    monkeypatch.setattr(template, "templates_dir", lambda: folder)
    render.write(root)
    (folder / "agents/python.md").unlink()
    manifest = folder / "agent-docs.toml"
    manifest.write_text(manifest.read_text().replace('    "python",\n', ""))
    if command == "init":
        assert apply_plan(root, {"PATH": ""}, hooks=False, beads=False) == 2
    else:
        with pytest.raises(ModuleNotFoundError, match=r"agents/python\.md"):
            render.write(root)


def test_manifest_owns_supported_subjects_before_first_adoption(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path)
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").touch()
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    (folder / "agents/python.md").unlink()
    manifest = folder / "agent-docs.toml"
    manifest.write_text(manifest.read_text().replace('    "python",\n', ""))
    monkeypatch.setattr(template, "templates_dir", lambda: folder)
    render.write(root)
    assert "docs/agents/python.md" not in (root / "AGENTS.md").read_text()
    assert not (root / "docs/agents/python.md").exists()


@pytest.mark.parametrize("command", ["render", "render-check", "init"])
def test_directory_agents_is_a_typed_refusal(tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str) -> None:
    (tmp_path / "AGENTS.md").mkdir()
    if command == "init":
        code = apply_plan(tmp_path, {"PATH": ""}, hooks=False, beads=False)
    else:
        code = main(["gate", "render", "--repo", str(tmp_path), *(["--check"] if command == "render-check" else [])])
    assert code == 2
    captured = capsys.readouterr()
    assert "cannot read AGENTS.md: Is a directory" in captured.err
    assert "Traceback" not in captured.err
    assert sorted(path.name for path in tmp_path.iterdir()) == ["AGENTS.md"]


@pytest.mark.parametrize("command", ["render", "render-check", "init"])
@pytest.mark.parametrize("problem", ["utf8", "permission"])
def test_unreadable_agents_is_a_typed_refusal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, command: str, problem: str
) -> None:
    path = tmp_path / "AGENTS.md"
    path.write_bytes(b"\xff" if problem == "utf8" else b"owner text\n")
    read = type(path).read_text

    def denied(target: Path, encoding: str | None = None, errors: str | None = None) -> str:
        if target == path:
            raise PermissionError(13, "Permission denied")
        return read(target, encoding=encoding, errors=errors)

    if problem == "permission":
        monkeypatch.setattr(type(path), "read_text", denied)
    if command == "init":
        code = apply_plan(tmp_path, {"PATH": ""}, hooks=False, beads=False)
    else:
        code = main(["gate", "render", "--repo", str(tmp_path), *(["--check"] if command == "render-check" else [])])
    assert code == 2
    message = capsys.readouterr().err
    assert "cannot read AGENTS.md:" in message
    assert "Traceback" not in message
    assert sorted(p.name for p in tmp_path.iterdir()) == ["AGENTS.md"]


@pytest.mark.parametrize("name", ["unlinked", "compose"])
def test_unlinked_unreadable_template_does_not_add_a_notice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    baseline = runner.run(root)
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    (folder / f"agents/{name}.md").write_bytes(b"\xff")
    monkeypatch.setattr(template, "templates_dir", lambda: folder)
    assert runner.run(root) == baseline
