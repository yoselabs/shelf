"""docs/agents/ is blueprint's: `blueprint gate render` writes every file the AGENTS.md block links, `render --check` fails on drift.

Placeholders come from `[agents]` in .config/blueprint.toml; a hand-written copy is never overwritten (shelf-m9xf.2).
"""

from __future__ import annotations

from hashlib import sha256
from typing import TYPE_CHECKING

import pytest
from blueprint import agents_docs, render
from blueprint.__main__ import main

from packages.blueprint.tests.agents_docs_support import EDITED, LEGACY_DRIFT, LEGACY_HEADER
from packages.blueprint.tests.agents_docs_support import agent_lines as _lines
from packages.blueprint.tests.agents_docs_support import agent_repo as _repo
from packages.blueprint.tests.apply_support import apply_plan

if TYPE_CHECKING:
    from pathlib import Path


def test_legacy_headers_are_adopted_only_when_the_body_matches(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    render.write(root)
    gate = root / "docs/agents/gate.md"
    body = gate.read_text().partition("\n")[2]
    gate.write_text(LEGACY_HEADER + body)
    assert _lines(root) == ["  docs/agents/gate.md: outdated: run blueprint gate render"]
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


def test_an_unlinked_legacy_doc_is_reported_and_preserved(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    render.write(root)
    (root / "docs/agents/old.md").write_text(LEGACY_HEADER + "gone\n")
    assert f"  docs/agents/old.md: {LEGACY_DRIFT}" in _lines(root)
    hand_written = root / "docs/agents/own.md"
    hand_written.write_text("# Our own rule\n")
    with pytest.raises(ModuleNotFoundError, match=LEGACY_DRIFT):
        render.write(root)
    assert (root / "docs/agents/old.md").read_text() == LEGACY_HEADER + "gone\n"
    assert hand_written.read_text() == "# Our own rule\n"
    assert f"  docs/agents/old.md: {LEGACY_DRIFT}" in _lines(root)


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


@pytest.mark.parametrize("command", ["render", "init"])
@pytest.mark.parametrize("linked", [True, False])
def test_ambiguous_legacy_doc_refuses_every_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str, *, linked: bool
) -> None:
    root = tmp_path
    (root / "AGENTS.md").write_text("<!-- blueprint:begin -->\n<!-- blueprint:end -->\n")
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    render.write(root)
    target = root / "docs/agents" / ("gate.md" if linked else "old.md")
    target.write_text(LEGACY_HEADER + "owner's rule\n")
    (root / ".config/blueprint/base.just").unlink()
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    directories = {p.relative_to(root) for p in root.rglob("*") if p.is_dir()}
    assert f"{target.relative_to(root)}: {LEGACY_DRIFT}" in "\n".join(render.drift(root))
    code = apply_plan(root, {"PATH": ""}, hooks=False, beads=False) if command == "init" else main(["gate", "render", "--repo", str(root)])
    assert code == 2
    assert LEGACY_DRIFT in capsys.readouterr().err
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert {p.relative_to(root) for p in root.rglob("*") if p.is_dir()} == directories


def test_the_refusal_names_every_blocked_doc_not_only_the_first(tmp_path: Path) -> None:
    """ogy proof 2026-12-18: eleven legacy docs blocked, the error named one."""
    root = tmp_path
    (root / "AGENTS.md").write_text("<!-- blueprint:begin -->\n<!-- blueprint:end -->\n")
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    render.write(root)
    for name in ("gate.md", "testing.md"):
        (root / "docs/agents" / name).write_text(LEGACY_HEADER + "owner's rule\n")
    with pytest.raises(ModuleNotFoundError) as caught:
        render.preflight(root)
    assert "docs/agents/gate.md" in str(caught.value)
    assert "docs/agents/testing.md" in str(caught.value)


@pytest.mark.parametrize("missing", [False, True])
def test_check_and_render_agree_on_legacy_refusal(tmp_path: Path, capsys: pytest.CaptureFixture[str], *, missing: bool) -> None:
    root = _repo(tmp_path)
    render.write(root)
    target = root / "docs/agents/testing.md"
    target.write_text(LEGACY_HEADER + "owner text\n")
    if missing:
        (root / ".config/blueprint.toml").write_text("[agents]\n")
    assert f"docs/agents/testing.md: {LEGACY_DRIFT}" in "\n".join(render.drift(root))
    for flags in (["--check"], []):
        assert main(["gate", "render", "--repo", str(root), *flags]) == 2
        message = capsys.readouterr().err
        assert LEGACY_DRIFT in message
        assert "Run `uv run blueprint gate render` and commit" not in message
