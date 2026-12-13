"""docs/agents/ is blueprint's: `blueprint gate render` writes every file the AGENTS.md block links, `render --check` fails on drift.

Placeholders come from `[agents]` in .config/blueprint.toml; a hand-written copy is never overwritten (shelf-m9xf.2).
"""

from __future__ import annotations

import json
import os
import runpy
import shutil
import sys
from hashlib import sha256
from typing import TYPE_CHECKING

import pytest
from blueprint import agents_docs, init, render, runner, template
from blueprint.__main__ import main

if TYPE_CHECKING:
    from importlib.machinery import ModuleSpec
    from pathlib import Path

BEGIN, END = "<!-- blueprint:begin -->", "<!-- blueprint:end -->"
LEGACY_HEADER = "<!-- rendered by `blueprint gate render`: never edit -->\n"
LEGACY_DRIFT = (
    "legacy header, cannot tell a hand edit from a template update; "
    "reconcile any edit (move its text to AGENTS.md or [agents]), then run blueprint gate render"
)
EDITED = "edited by hand since it was rendered; reconcile it (move its text to AGENTS.md or [agents]) then delete the file and render again"
VALUES = """[agents]
scenario_dir = "tests/features/"
unit_dir = "tests/"
architecture_dir = "tests/"
layer_config = "[tool.importlinter] in pyproject.toml"
hot_files = "uv.lock"
core = "src/core"
"""


def _repo(root: Path, *, values: str = VALUES) -> Path:
    (root / "AGENTS.md").write_text(f"# AGENTS.md\n\n{BEGIN}\n{END}\n")
    (root / ".config").mkdir()
    (root / ".config/blueprint.toml").write_text(values)
    return root


def _lines(root: Path) -> list[str]:
    return [line for line in render.drift(root) if "docs/agents/" in line]


@pytest.mark.parametrize("unavailable", ["package", "block", "doc", "manifest", "invalid", "utf8", "available", "off"])
@pytest.mark.parametrize("command", [("check",), ("check", "--brief"), ("check", "--json"), ("plan",), ("plan", "--json")])
def test_check_and_plan_name_unavailable_agent_templates_without_changing_verdicts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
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
    capsys.readouterr()
    main([command[0], "--repo", str(root), *command[1:]])
    output = capsys.readouterr().out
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


@pytest.mark.parametrize("command", ["check", "plan"])
@pytest.mark.parametrize("unreadable", ["utf-8", "permission"])
def test_check_and_plan_do_not_crash_on_unreadable_agents(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str, unreadable: str
) -> None:
    """shelf-nbmm.21: template notices cannot bypass the checkpoint crash guard."""
    if unreadable == "permission" and os.geteuid() == 0:
        pytest.skip("root can read files with no read permission")
    root = _repo(tmp_path)
    agents = root / "AGENTS.md"
    mode = agents.stat().st_mode
    if unreadable == "utf-8":
        agents.write_bytes(b"\xff")
    else:
        agents.chmod(0)
    try:
        result = runner.run(root)
        assert result.rows
        notice = f"cannot read AGENTS.md: {'invalid UTF-8' if unreadable == 'utf-8' else 'Permission denied'}"
        assert result.notices.count(notice) == 1
        assert main([command, "--repo", str(root)]) == (result.exit_code if command == "check" else 0)
        captured = capsys.readouterr()
        assert captured.out.count(notice) == 1
        assert "Traceback" not in captured.out + captured.err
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
        assert str(stopped.value) == f"agent-doc templates unavailable: invalid manifest {manifest}: cannot read: Permission denied"
    finally:
        manifest.chmod(mode)


def test_render_writes_every_linked_doc_with_its_values_and_then_the_check_passes(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    changed = render.write(root)
    assert "docs/agents/gate.md" in changed
    testing = (root / "docs/agents/testing.md").read_text()
    assert testing.startswith(agents_docs.HEADER)
    assert "tests/features/" in testing
    assert "{{" not in testing
    assert not _lines(root)


def test_a_modified_rendered_doc_is_reported_and_preserved(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path)
    render.write(root)
    gate = root / "docs/agents/gate.md"
    gate.write_text(gate.read_text() + "edited\n")
    before = gate.read_bytes()
    assert f"  docs/agents/gate.md: {EDITED}" in _lines(root)
    assert main(["gate", "render", "--repo", str(root), "--check"]) == 1
    assert EDITED in capsys.readouterr().err
    assert "docs/agents/gate.md" not in render.write(root)
    assert gate.read_bytes() == before
    assert f"  docs/agents/gate.md: {EDITED}" in _lines(root)


def test_a_template_update_rewrites_only_an_unedited_render(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    monkeypatch.setattr(template, "templates_dir", lambda: folder)
    render.write(root)
    source = folder / "agents/gate.md"
    source.write_text(source.read_text() + "\nNew template rule.\n")
    assert "  docs/agents/gate.md: outdated: run blueprint gate render" in _lines(root)
    assert render.write(root) == ["docs/agents/gate.md"]
    assert (root / "docs/agents/gate.md").read_text().endswith("\nNew template rule.\n")
    assert not _lines(root)


def test_legacy_headers_are_adopted_once_even_if_the_body_was_edited(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    render.write(root)
    gate = root / "docs/agents/gate.md"
    gate.write_text(LEGACY_HEADER + "legacy content\n")
    assert f"  docs/agents/gate.md: {LEGACY_DRIFT}" in _lines(root)
    assert render.write(root) == ["docs/agents/gate.md"]
    assert "sha256=" in gate.read_text().splitlines()[0]
    assert not _lines(root)
    assert render.write(root) == []


@pytest.mark.parametrize("damage", ["short", "uppercase", "missing-suffix", "header-only"])
@pytest.mark.parametrize("linked", [False, True])
def test_damaged_hash_headers_are_reported_and_preserved(tmp_path: Path, damage: str, *, linked: bool) -> None:
    """shelf-nbmm.28: damaged provenance cannot authorize overwriting or deleting a doc."""
    root = _repo(tmp_path)
    render.write(root)
    gate = root / "docs/agents/gate.md"
    header, body = gate.read_text().split("\n", 1)
    digest = sha256(body.encode()).hexdigest()[:16]
    if damage == "short":
        content = header.replace(digest, digest[:8]) + "\n" + body
    elif damage == "uppercase":
        content = header.replace(digest, digest.upper()) + "\n" + body
    elif damage == "missing-suffix":
        content = header.removesuffix(": never edit -->") + "\n" + body
    else:
        content = header
    target = gate if linked else root / "docs/agents/old.md"
    target.write_text(content)
    before = target.read_bytes()
    reason = f"  {target.relative_to(root)}: {EDITED}"
    assert reason in _lines(root)
    assert render.write(root) == []
    assert target.read_bytes() == before
    assert reason in _lines(root)


def test_render_hashes_the_substituted_body_stably_and_does_not_rewrite_it(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    render.write(root)
    gate = root / "docs/agents/testing.md"
    before = gate.read_bytes()
    header, body = before.decode().split("\n", 1)
    digest = sha256(body.encode()).hexdigest()[:16]
    assert header == f"<!-- rendered by `blueprint gate render` sha256={digest}: never edit -->"
    modified = gate.stat().st_mtime_ns
    assert render.write(root) == []
    assert gate.read_bytes() == before
    assert gate.stat().st_mtime_ns == modified
    assert agents_docs.rendered(root)[0]["docs/agents/testing.md"].encode() == before


def test_render_recognizes_body_edits_without_reading_mtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path)
    render.write(root)
    gate = root / "docs/agents/gate.md"
    before = gate.read_text()
    # A stat result fixed at its pre-edit value also preserves is_file/is_dir behaviour.
    original_stat = type(gate).stat
    fixed = gate.stat()
    gate.write_text(before + "owner's rule\n")
    monkeypatch.setattr(type(gate), "stat", lambda path, **kwargs: fixed if path == gate else original_stat(path, **kwargs))
    assert f"  docs/agents/gate.md: {EDITED}" in _lines(root)
    assert render.write(root) == []
    assert gate.read_text() == before + "owner's rule\n"


def test_a_missing_value_names_the_key_and_the_file_is_not_written(tmp_path: Path) -> None:
    root = _repo(tmp_path, values=VALUES.replace('core = "src/core"\n', ""))
    render.write(root)
    assert not (root / "docs/agents/health.md").exists()
    assert "  docs/agents/health.md: set `core` under [agents] in .config/blueprint.toml" in _lines(root)


def test_a_hand_written_copy_is_never_overwritten_and_the_check_names_it(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "docs/agents").mkdir(parents=True)
    (root / "docs/agents/gate.md").write_text("# The gate\n\nour own rule\n")
    render.write(root)
    assert (root / "docs/agents/gate.md").read_text() == "# The gate\n\nour own rule\n"
    assert f"  docs/agents/gate.md: {agents_docs.HAND_WRITTEN}" in _lines(root)


def test_an_unlinked_header_marked_doc_is_reported_and_removed(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    render.write(root)
    (root / "docs/agents/old.md").write_text(LEGACY_HEADER + "gone\n")
    assert "  docs/agents/old.md: no longer rendered" in _lines(root)
    hand_written = root / "docs/agents/own.md"
    hand_written.write_text("# Our own rule\n")
    assert "docs/agents/old.md (removed)" in render.write(root)
    assert not (root / "docs/agents/old.md").exists()
    assert hand_written.read_text() == "# Our own rule\n"
    assert not _lines(root)


@pytest.mark.parametrize("edited", [False, True])
def test_unlinked_hashed_docs_are_removed_only_if_unedited(tmp_path: Path, *, edited: bool) -> None:
    root = _repo(tmp_path)
    render.write(root)
    old = root / "docs/agents/old.md"
    content = (root / "docs/agents/gate.md").read_text() + ("owner's rule\n" if edited else "")
    old.write_text(content)
    reason = EDITED if edited else "no longer rendered"
    assert f"  docs/agents/old.md: {reason}" in _lines(root)
    changed = render.write(root)
    assert ("docs/agents/old.md (removed)" in changed) is not edited
    if edited:
        assert old.read_text() == content
        assert f"  docs/agents/old.md: {EDITED}" in _lines(root)
    else:
        assert not old.exists()
        assert not _lines(root)


@pytest.mark.parametrize("command", ["render", "init", "check", "docs", "drift"])
@pytest.mark.parametrize("unreadable", ["utf-8", "permission"])
def test_unreadable_stale_doc_refuses_before_any_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str, unreadable: str
) -> None:
    """shelf-nbmm.26: stale-file classification must finish before any render writes."""
    if unreadable == "permission" and os.geteuid() == 0:
        pytest.skip("root can read files with mode 000")
    root = _repo(tmp_path)
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    (root / "docs/agents").mkdir(parents=True)
    stale = root / "docs/agents/stale.md"
    stale.write_bytes(LEGACY_HEADER.encode() + (b"\xff" if unreadable == "utf-8" else b"stale\n"))
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    directories = {p.relative_to(root) for p in root.rglob("*") if p.is_dir()}
    mode = stale.stat().st_mode
    if unreadable == "permission":
        stale.chmod(0)
    try:
        if command == "docs":
            with pytest.raises(ModuleNotFoundError) as stopped:
                agents_docs.write(root)
            message = str(stopped.value)
        elif command == "drift":
            lines = agents_docs.drift(root)
            assert len(lines) == 1
            message = lines[0]
        else:
            if command == "init":
                code = init.run(root, hooks=False, beads=False, env={"PATH": ""})
            else:
                code = main(["gate", "render", "--repo", str(root), *(["--check"] if command == "check" else [])])
            assert code == (1 if command == "check" else 2)
            message = capsys.readouterr().err
            if command != "check":
                assert len(message.splitlines()) == 1
        assert "docs/agents/stale.md" in message
        assert "cannot read" in message
        assert ("invalid UTF-8" if unreadable == "utf-8" else "permission denied") in message
        assert "Traceback" not in message
    finally:
        stale.chmod(mode)
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert {p.relative_to(root) for p in root.rglob("*") if p.is_dir()} == directories


@pytest.mark.parametrize("command", ["render", "init", "check"])
@pytest.mark.parametrize("problem", ["utf-8", "permission", "directory", "unlink"])
def test_agent_doc_io_failure_is_clean_and_preserves_tree(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str, problem: str
) -> None:
    """shelf-nbmm.31: bad linked targets and unremovable stale docs refuse before writes."""
    if problem in {"permission", "unlink"} and os.geteuid() == 0:
        pytest.skip("root bypasses mode permissions")
    root = _repo(tmp_path)
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    render.write(root)
    (root / ".config/blueprint/base.just").unlink()
    target = root / "docs/agents/gate.md"
    if problem == "utf-8":
        target.write_bytes(b"\xff")
    elif problem == "directory":
        target.unlink()
        target.mkdir()
    elif problem == "unlink":
        target = root / "docs/agents/stale.md"
        target.write_text(LEGACY_HEADER + "stale\n")
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    directories = {p.relative_to(root) for p in root.rglob("*") if p.is_dir()}
    restricted = target.parent if problem == "unlink" else target
    mode = restricted.stat().st_mode
    if problem in {"permission", "unlink"}:
        restricted.chmod(0 if problem == "permission" else 0o555)
    try:
        if command == "init":
            code = init.run(root, hooks=False, beads=False, env={"PATH": ""})
        else:
            code = main(["gate", "render", "--repo", str(root), *(["--check"] if command == "check" else [])])
        assert code == (1 if command == "check" else 2)
        message = capsys.readouterr().err
        assert str(target.relative_to(root)) in message
        reason = {"utf-8": "invalid UTF-8", "directory": "is a directory", "permission": "permission denied", "unlink": "permission denied"}
        if command == "check" and problem == "unlink":
            assert "docs/agents/stale.md: no longer rendered" in message
            assert ".config/blueprint/base.just: missing" in message
            assert "permission denied" not in message
        else:
            assert reason[problem] in message
        if command == "check" and problem != "unlink":
            assert "Run `uv run blueprint gate render`" not in message
            assert ".config/blueprint/base.just: missing" in message
        assert "Traceback" not in message
        assert str(root) not in message
        assert "[Errno" not in message
        assert "AGENTS.md:" not in message
        if command != "check":
            assert len(message.splitlines()) == 1
    finally:
        restricted.chmod(mode)
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert {p.relative_to(root) for p in root.rglob("*") if p.is_dir()} == directories


@pytest.mark.parametrize("command", ["render", "init"])
@pytest.mark.parametrize("blocked", ["linked", "new-doc", "part", "justfile", "agents", "new-parts", "new-parent", "stale-part"])
def test_render_checks_write_permissions_before_mutation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str, blocked: str
) -> None:
    """shelf-nbmm.31: readable but unwritable render targets refuse before the first write."""
    if os.geteuid() == 0:
        pytest.skip("root bypasses mode permissions")
    root = _repo(tmp_path)
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    render.write(root)
    linked = root / "docs/agents/gate.md"
    linked.write_text(LEGACY_HEADER + "outdated\n")
    part = root / ".config/blueprint/base.just"
    part.write_text("# outdated\n")
    agents = root / "AGENTS.md"
    agents.write_text(f"# Instructions\n{BEGIN}\n{END}\n")
    justfile = root / "justfile"
    justfile.write_text("# owner's recipe\n")
    target = {
        "linked": linked,
        "new-doc": linked,
        "part": part,
        "justfile": justfile,
        "agents": agents,
        "new-parts": part,
        "new-parent": part,
        "stale-part": root / ".config/blueprint/old.just",
    }[blocked]
    restricted = target
    if blocked == "new-parent":
        shutil.rmtree(part.parent)
        restricted = part.parent.parent
    elif blocked in {"new-doc", "new-parts"}:
        target.unlink()
        restricted = target.parent
    elif blocked == "stale-part":
        target.write_text("# stale\n")
        restricted = target.parent
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    directories = {p.relative_to(root) for p in root.rglob("*") if p.is_dir()}
    mode = restricted.stat().st_mode
    restricted.chmod(0o555 if restricted.is_dir() else 0o444)
    try:
        code = (
            init.run(root, hooks=False, beads=False, env={"PATH": ""})
            if command == "init"
            else main(["gate", "render", "--repo", str(root)])
        )
        assert code == 2
        message = capsys.readouterr().err
        assert "permission denied" in message
        assert str(target.relative_to(root)) in message
        assert str(root) not in message
        assert len(message.splitlines()) == 1
    finally:
        restricted.chmod(mode)
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert {p.relative_to(root) for p in root.rglob("*") if p.is_dir()} == directories


@pytest.mark.parametrize("content", ["current", "hand-written", "edited"])
def test_render_does_not_require_write_access_to_preserved_docs(tmp_path: Path, content: str) -> None:
    """shelf-nbmm.31: permission preflight checks only files the render intends to change."""
    if os.geteuid() == 0:
        pytest.skip("root bypasses mode permissions")
    root = _repo(tmp_path)
    render.write(root)
    linked = root / "docs/agents/gate.md"
    if content == "hand-written":
        linked.write_text("owner's rule\n")
    elif content == "edited":
        linked.write_text(linked.read_text() + "owner's rule\n")
    before = linked.read_bytes()
    mode = linked.stat().st_mode
    linked.chmod(0o444)
    try:
        assert render.write(root) == []
        assert linked.read_bytes() == before
    finally:
        linked.chmod(mode)


@pytest.mark.parametrize("command", ["check", "plan"])
def test_read_only_stale_doc_does_not_change_audit_or_plan(tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str) -> None:
    """shelf-nbmm.31: write permissions are irrelevant to read-only reporting."""
    if os.geteuid() == 0:
        pytest.skip("root bypasses mode permissions")
    root = _repo(tmp_path)
    render.write(root)
    (root / "docs/agents/stale.md").write_text(LEGACY_HEADER + "stale\n")
    (root / ".config/blueprint/base.just").unlink()
    before = render.drift(root)
    main([command, "--repo", str(root)])
    expected = capsys.readouterr()
    folder = root / "docs/agents"
    mode = folder.stat().st_mode
    folder.chmod(0o555)
    try:
        assert render.drift(root) == before
        assert "  docs/agents/stale.md: no longer rendered" in before
        assert "  .config/blueprint/base.just: missing" in before
        main([command, "--repo", str(root)])
        actual = capsys.readouterr()
        assert actual == expected
    finally:
        folder.chmod(mode)


@pytest.mark.parametrize("module_path", [None, "missing/package.py"])
def test_init_does_not_hide_an_unrelated_missing_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, module_path: str | None) -> None:
    """shelf-nbmm.31: expected render refusals must not mask a programming error in apply."""
    root = _repo(tmp_path)
    project = root / "pyproject.toml"
    project.write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    original = type(project).write_text

    def write(path: Path, text: str, encoding: str | None = None, errors: str | None = None, newline: str | None = None) -> int:
        if path == project:
            message = "unrelated missing module"
            raise ModuleNotFoundError(message, path=module_path)
        return original(path, text, encoding=encoding, errors=errors, newline=newline)

    monkeypatch.setattr(type(project), "write_text", write)
    with pytest.raises(ModuleNotFoundError, match="unrelated missing module"):
        init.run(root, hooks=False, beads=False, env={"PATH": ""})


@pytest.mark.parametrize("blocked", ["new-size-part", "tools", "policy", "npmrc", "pyproject", "hooks", "beads", "mise"])
def test_init_checks_all_planned_writes_before_mutation(tmp_path: Path, capsys: pytest.CaptureFixture[str], blocked: str) -> None:
    """shelf-nbmm.33: preset-dependent render and later setup writes refuse without changing the tree."""
    if os.geteuid() == 0:
        pytest.skip("root bypasses mode permissions")
    root = _repo(
        tmp_path,
        values=VALUES + '\n[profile]\nkind = "infrastructure"\ntraits = ["deployed"]\n\n[[module]]\npath = "."\nstack = "node"\n',
    )
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    (root / "Dockerfile").write_text("FROM python:3.14\n")
    (root / "compose.yml").write_text("services:\n  db:\n    image: postgres:17\n")
    (root / "package.json").write_text('{"name":"example","devDependencies":{"vite":"1"}}')
    (root / "vite.config.js").write_text("export default {}\n")
    (root / ".npmrc").write_text("engine-strict=false\n")
    (root / "tools").mkdir()
    (root / "policy").mkdir()
    if blocked in {"hooks", "beads", "mise"}:
        with (root / "pyproject.toml").open("a") as handle:
            handle.write("\n[tool.shelf-size]\ncode-file = 400\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in {"beads": ("bd",), "mise": ("uv",)}.get(blocked, ()):
        executable = bin_dir / tool
        executable.write_text("#!/bin/sh\nprintf '1.2.3\\n'\n")
        executable.chmod(0o755)
    render.write(root)
    if blocked == "new-size-part":
        assert not (root / ".config/blueprint/guards.just").exists()
    target = {
        "new-size-part": ".config/blueprint/guards.just",
        "tools": "tools/check_dockerfile_pins.py",
        "policy": "policy/compose.rego",
        "npmrc": ".npmrc",
        "pyproject": "pyproject.toml",
        "hooks": ".config/pre-commit-config.yaml",
        "beads": ".beads",
        "mise": ".config/mise.toml",
    }[blocked]
    restricted = root / target
    if blocked in {"new-size-part", "tools", "policy", "hooks", "mise"}:
        restricted = restricted.parent
    elif blocked == "beads":
        restricted = root
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    directories = {p.relative_to(root) for p in root.rglob("*") if p.is_dir()}
    mode = restricted.stat().st_mode
    restricted.chmod(0o555 if restricted.is_dir() else 0o444)
    try:
        assert init.run(root, hooks=blocked == "hooks", beads=blocked == "beads", env={"PATH": str(bin_dir)}) == 2
        message = capsys.readouterr().err
        assert target in message
        assert "permission denied" in message
        assert str(root) not in message
        assert len(message.splitlines()) == 1
    finally:
        restricted.chmod(mode)
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert {p.relative_to(root) for p in root.rglob("*") if p.is_dir()} == directories


@pytest.mark.parametrize("command", ["render", "init"])
@pytest.mark.parametrize("change", ["edited", "hand-written", "gone", "denied"])
def test_stale_doc_changes_during_render_are_handled_safely(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: str, change: str
) -> None:
    """shelf-nbmm.31: cleanup preserves concurrent edits and diagnoses late unlink failures."""
    root = _repo(tmp_path)
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    render.write(root)
    stale = root / "docs/agents/stale.md"
    linked = root / "docs/agents/gate.md"
    content = linked.read_text()
    stale.write_text(content)
    linked.write_text(LEGACY_HEADER + "outdated\n")
    part = root / ".config/blueprint/base.just"
    part.unlink()
    original_write = type(part).write_text
    original_unlink = type(stale).unlink

    def write(path: Path, text: str, encoding: str | None = None, errors: str | None = None, newline: str | None = None) -> int:
        if path == linked and change in {"edited", "hand-written"}:
            stale.write_text(content + "owner's edit\n" if change == "edited" else "owner's replacement\n")
        return original_write(path, text, encoding=encoding, errors=errors, newline=newline)

    def unlink(path: Path, *, missing_ok: bool = False) -> None:
        if path == stale:
            if change == "denied":
                raise PermissionError(13, "Permission denied", str(path))
            if change == "gone":
                original_unlink(path)
        original_unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(type(part), "write_text", write)
    monkeypatch.setattr(type(stale), "unlink", unlink)
    if command == "init":
        code = init.run(root, hooks=False, beads=False, env={"PATH": ""})
    else:
        code = main(["gate", "render", "--repo", str(root)])
    message = capsys.readouterr().err
    assert "Traceback" not in message
    if change == "denied":
        assert code == 2
        assert message.strip() == f"{command}: cannot remove agent doc docs/agents/stale.md: permission denied"
        assert stale.read_text() == content
    else:
        assert code == (1 if command == "init" else 0)
        if change == "gone":
            assert not stale.exists()
        else:
            assert stale.read_text() == (content + "owner's edit\n" if change == "edited" else "owner's replacement\n")


@pytest.mark.parametrize("command", [("gate", "render"), ("init",)])
@pytest.mark.parametrize("unavailable", ["absent", "import-error"])
def test_missing_templates_refuse_commands_before_any_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: tuple[str, ...], unavailable: str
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
        code = main([*command, "--repo", str(root)])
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
    assert stopped.value.code == 1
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
        assert init.run(root, hooks=False, beads=False, env={"PATH": ""}) == 2
        message = capsys.readouterr().err
    elif command == "cli":
        assert main(["gate", "render", "--repo", str(root)]) == 2
        message = capsys.readouterr().err
    elif command == "check":
        assert render.check(root) == 1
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

    if command == "init":
        code = init.run(root, hooks=False, beads=False, env={"PATH": ""})
    else:
        code = main(["gate", "render", "--repo", str(root)])
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert {p.relative_to(root) for p in root.rglob("*") if p.is_dir()} == directories
    assert code == 2
    message = capsys.readouterr().err
    assert "agent-doc templates unavailable: invalid manifest " in message
    assert "agent-docs.toml" in message
    assert problem in message


def test_render_library_preserves_missing_templates_exception(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path)
    monkeypatch.setattr(template, "templates_dir", lambda: None)
    with pytest.raises(ModuleNotFoundError, match="templates unavailable"):
        render.write(root)


@pytest.mark.parametrize("hand_written", [False, True])
@pytest.mark.parametrize("command", ["render", "init", "cli"])
def test_a_retired_link_is_dropped_and_only_its_generated_doc_is_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, hand_written: bool, command: str
) -> None:
    """shelf-nbmm.25: a declared retirement must not look like an incomplete install."""
    root = tmp_path / "repo"
    root.mkdir()
    roles = ("toolchain", "formatter", "linter", "types", "spelling", "dependencies", "tests", "coverage", "architecture", "hooks")
    tools = "".join(f'{role}_{field} = "example"\n' for role in roles for field in ("tool", "run"))
    _repo(root, values=VALUES + tools + 'inner_loop = "just test"\nglossary_file = "CONTEXT.md"\n')
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    render.write(root)
    gate = root / "docs/agents/gate.md"
    content = "# Our own gate\n"
    if hand_written:
        gate.write_text(content)
    folder = tmp_path / "templates"
    shutil.copytree(template.require_templates(), folder)
    (folder / "agents/gate.md").unlink()
    block = folder / "agents-md-block.md"
    block.write_text("\n".join(line for line in block.read_text().splitlines() if "docs/agents/gate.md" not in line) + "\n")
    required = ", ".join(f'"{p.stem}"' for p in sorted((folder / "agents").glob("*.md")))
    (folder / "agent-docs.toml").write_text(f'required = [{required}]\nretired = ["gate"]\n')
    monkeypatch.setattr(template, "templates_dir", lambda: folder)

    assert not any("templates unavailable" in line for line in render.drift(root))
    if command == "init":
        # This minimal repo still has audit findings (1); a template refusal returns 2 before applying anything.
        assert init.run(root, hooks=False, beads=False, env={"PATH": ""}) == 1
    elif command == "cli":
        assert main(["gate", "render", "--repo", str(root)]) == 0
    else:
        changed = render.write(root)
        assert ("docs/agents/gate.md (removed)" in changed) is not hand_written
    assert "docs/agents/gate.md" not in (root / "AGENTS.md").read_text()
    if hand_written:
        assert gate.read_text() == content
    else:
        assert not gate.exists()
    assert not render.drift(root)
    assert render.write(root) == []


def test_render_cli_reports_missing_templates_with_exit_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    monkeypatch.setattr(template, "templates_dir", lambda: None)
    assert main(["gate", "render", "--repo", str(root)]) == 2
    assert template.UNAVAILABLE in capsys.readouterr().err


def test_an_old_copy_equal_to_its_template_is_adopted(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    render.write(root)
    editing = root / "docs/agents/editing.md"
    editing.write_text(editing.read_text().split("\n", 1)[1])
    assert render.write(root) == ["docs/agents/editing.md"]
    assert editing.read_text().startswith(agents_docs.HEADER)


def test_writing_for_agents_is_rendered_in_every_repo_and_listed_in_the_block(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    render.write(root)
    assert (root / "docs/agents/writing-for-agents.md").is_file()
    assert (
        "[docs/agents/writing-for-agents.md](docs/agents/writing-for-agents.md) | before writing text an agent reads"
        in (root / "AGENTS.md").read_text()
    )
