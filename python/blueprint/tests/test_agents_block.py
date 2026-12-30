from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

import pytest
from python.blueprint.tests.agents_docs_support import VALUES
from python.blueprint.tests.apply_plan_support import audit_checks, fake_the_cli_tools, tree_digest

from blueprint import agents_block, agents_docs, apply, model, render, runner, status, template

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from blueprint.testing import Repo

BEGIN, END = "<!-- blueprint:begin -->", "<!-- blueprint:end -->"
_ROLES = ("toolchain", "formatter", "linter", "types", "spelling", "dependencies", "tests", "coverage", "architecture", "hooks")
_TOOL_VALUES = "".join(f'{role}_{field} = "example"\n' for role in _ROLES for field in ("tool", "run"))
_ALL_VALUES = VALUES + _TOOL_VALUES + 'inner_loop = "just test"\nglossary_file = "CONTEXT.md"\n'


@pytest.fixture
def template_location(monkeypatch: pytest.MonkeyPatch) -> Callable[[Path | None], None]:
    def set_folder(folder: Path | None) -> None:
        monkeypatch.setattr(template, "templates_dir", lambda: folder)

    return set_folder


def _repo(root: Path, agents: str) -> Path:
    (root / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    (root / "AGENTS.md").write_text(agents)
    return root


def _block_lines(root: Path) -> list[str]:
    return [line for line in render.drift(root) if "AGENTS.md" in line]


def test_a_repo_without_markers_or_agent_docs_is_not_judged(tmp_path: Path) -> None:
    root = _repo(tmp_path, "# AGENTS.md\n\nOwn text.\n")
    assert not _block_lines(root)
    render.write(root)
    assert (root / "AGENTS.md").read_text() == "# AGENTS.md\n\nOwn text.\n"


def test_the_plan_offers_adoption_and_names_all_missing_owner_values(tmp_path: Path) -> None:
    root = _repo(tmp_path, "# My instructions\n\nKeep every line.\n")
    before = tree_digest(root)
    found = status.build(root, {}, runner.run(root, concern="agents", env={}))
    shown = status.text(found)
    assert "adopt agent docs" in shown
    keys = ("scenario_dir", "unit_dir", "architecture_dir", "layer_config", "inner_loop", "glossary_file")
    for key in (*keys, *(f"{role}_{field}" for role in _ROLES for field in ("tool", "run"))):
        assert f"`{key}` under [agents] in .config/blueprint.toml" in shown
    assert tree_digest(root) == before
    assert not any("adopt" in row.id for row in found.run.rows)


@pytest.mark.parametrize("ending", ["\n\n\n", "\n", "", "\r\n"])
def test_the_approved_adoption_fix_preserves_existing_bytes_and_converges(tmp_path: Path, ending: str) -> None:
    original = ("# My instructions\n\nKeep every line." + ending).encode()
    root = _repo(tmp_path, "")
    (root / "AGENTS.md").write_bytes(original)
    (root / ".config").mkdir()
    (root / ".config/blueprint.toml").write_text(_ALL_VALUES)
    rows = runner.run(root, concern="agents", env={}).rows
    diffs = apply.fixes(root, {}, rows)
    assert "agents.adopt-docs" in diffs
    before = tree_digest(root)
    assert not apply.apply(root, "agents.adopt-docs", yes=False, env={}).applied
    assert tree_digest(root) == before
    assert apply.apply(root, "agents.adopt-docs", yes=True, env={}).applied
    updated = (root / "AGENTS.md").read_bytes()
    assert updated.startswith(original)
    assert BEGIN.encode() in updated
    assert (root / "docs/agents/testing.md").is_file()
    assert "agents.adopt-docs" not in apply.fixes(root, {}, rows)
    assert not any("adopt agent docs" in step for step in status.build(root, {}, runner.run(root, concern="agents", env={})).writes)


@pytest.mark.parametrize("content", ["owner", "template"])
def test_adoption_reports_and_preserves_an_owner_doc_even_if_it_matches_the_template(tmp_path: Path, content: str) -> None:
    root = _repo(tmp_path, "# Mine\n")
    (root / ".config").mkdir()
    (root / ".config/blueprint.toml").write_text(_ALL_VALUES)
    (root / "docs/agents").mkdir(parents=True)
    text = "# My testing rules\n" if content == "owner" else agents_docs.rendered(root)[0]["docs/agents/testing.md"].partition("\n")[2]
    (root / "docs/agents/testing.md").write_text(text)
    before = tree_digest(root)
    found = status.build(root, {}, runner.run(root, concern="agents", env={}))
    assert "docs/agents/testing.md" in status.text(found)
    assert "agents.adopt-docs" not in dict(found.diffs)
    assert not apply.apply(root, "agents.adopt-docs", yes=True, env={}).applied
    assert tree_digest(root) == before


def test_bare_plan_and_digest_approval_adopt_without_changing_existing_lines(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_the_cli_tools(repo, monkeypatch)
    audit_checks(monkeypatch, "agents.instructions")
    root = _repo(repo.root, "# My instructions\r\n\r\nKeep every line.\r\n")
    repo.write(".config/blueprint.toml", _ALL_VALUES)
    repo.commit()
    original = (root / "AGENTS.md").read_bytes()
    before = tree_digest(root)
    status.command(root, repo.env, audit=False, as_json_=False, concern=None, write=False)
    shown = capsys.readouterr().out
    assert "adopt agent docs" in shown
    assert tree_digest(root) == before
    digest = next(line.removeprefix("Digest: ") for line in shown.splitlines() if line.startswith("Digest: "))
    assert status.apply(root, repo.env, "not-approved") == 2
    assert tree_digest(root) == before
    assert status.apply(root, repo.env, digest) in {0, 1}
    assert (root / "AGENTS.md").read_bytes().startswith(original)
    assert (root / "docs/agents/testing.md").is_file()
    capsys.readouterr()
    status.command(root, repo.env, audit=False, as_json_=False, concern=None, write=False)
    assert "adopt agent docs" not in capsys.readouterr().out


def test_blocked_adoption_allows_an_unrelated_repair_and_preserves_owner_docs(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_the_cli_tools(repo, monkeypatch)
    audit_checks(monkeypatch, "agents.worktrees")
    root = _repo(repo.root, "# My instructions\n")
    repo.write(".config/blueprint.toml", _ALL_VALUES)
    repo.write("docs/agents/testing.md", "# My testing rules\n")
    repo.commit()
    original = (root / "docs/agents/testing.md").read_bytes()
    status.command(root, repo.env, audit=False, as_json_=False, concern=None, write=False)
    shown = capsys.readouterr().out
    assert "existing file, never overwritten" in shown
    digest = next(line.removeprefix("Digest: ") for line in shown.splitlines() if line.startswith("Digest: "))
    assert status.apply(root, repo.env, digest) in {0, 1}
    assert (root / "docs/agents/testing.md").read_bytes() == original
    assert ".claude/worktrees/" in (root / ".gitignore").read_text()


@pytest.mark.parametrize("failing", [False, True])
def test_optional_adoption_preserves_the_audit_state_and_can_be_approved(
    repo: Repo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    template_location: Callable[[Path | None], None],
    *,
    failing: bool,
) -> None:
    fake_the_cli_tools(repo, monkeypatch)
    uv = repo.bin_dir / "uv"
    uv.write_text(uv.read_text().replace('*"gate render")', '*"gate render"|*"gate render --check")'))
    audit_checks(monkeypatch, "agents.instructions")
    folder = repo.root.parent / "templates"
    shutil.copytree(template.require_templates(), folder)
    defaults = folder / "agent-doc-defaults.toml"
    template_location(folder)
    root = _repo(repo.root, "# My instructions\n")
    repo.write(".config/blueprint.toml", "[settings]\nno-hooks = true\n")
    repo.commit()
    planned = status.judged(root, repo.env, audit=False, concern=None)
    found = status.build(root, repo.env, planned.run, planned.fixable)
    assert status.apply(root, repo.env, found.digest) in {0, 1}
    assert status.command(root, repo.env, audit=True, as_json_=False, concern=None, write=False) == 0
    defaults.write_text(defaults.read_text() + _ALL_VALUES.removeprefix("[agents]\n"))
    if failing:
        repo.write("CLAUDE.local.md", "Additional instructions\n")
    capsys.readouterr()
    before = tree_digest(root)
    assert status.command(root, repo.env, audit=True, as_json_=False, concern=None, write=False) == int(failing)
    shown = capsys.readouterr().out
    assert f"State: {'failing' if failing else 'current'}" in shown
    assert "fix agents.adopt-docs" in shown
    assert "Next: optional: blueprint apply --approve" in shown
    assert tree_digest(root) == before
    digest = next(line.removeprefix("Digest: ") for line in shown.splitlines() if line.startswith("Digest: "))
    assert status.apply(root, repo.env, digest) in {0, 1}
    assert (root / "docs/agents/testing.md").is_file()


def test_a_stale_block_fails_the_check_naming_agents_md(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path, f"# AGENTS.md\n\nMine.\n\n{BEGIN}\nold rule\n{END}\n\nAfter.\n")
    assert _block_lines(root)
    assert render.check(root) == 1
    assert "AGENTS.md" in capsys.readouterr().err


def test_write_replaces_only_the_block_and_then_the_check_passes(tmp_path: Path) -> None:
    root = _repo(tmp_path, f"# AGENTS.md\n\nMine.\n\n{BEGIN}\nold rule\n{END}\n\nAfter.\n")
    assert "AGENTS.md (managed block)" in render.write(root)
    text = (root / "AGENTS.md").read_text()
    assert text.startswith("# AGENTS.md\n\nMine.\n\n" + BEGIN)
    assert text.endswith(END + "\n\nAfter.\n")
    assert "old rule" not in text
    assert "`just check`" in text
    assert not _block_lines(root)


def test_agent_docs_without_markers_get_the_block_appended(tmp_path: Path) -> None:
    root = _repo(tmp_path, "# AGENTS.md\n\nMine.\n")
    (root / "docs/agents").mkdir(parents=True)
    assert _block_lines(root) == ["  AGENTS.md: no managed block (blueprint:begin/end markers)"]
    render.write(root)
    text = (root / "AGENTS.md").read_text()
    assert text.startswith("# AGENTS.md\n\nMine.\n\n" + BEGIN)
    assert not _block_lines(root)


def test_missing_templates_fail_the_check_instead_of_passing(tmp_path: Path, template_location: Callable[[Path | None], None]) -> None:
    root = _repo(tmp_path, f"{BEGIN}\nanything\n{END}\n")
    template_location(None)
    assert render.drift(root) == [f"  {template.UNAVAILABLE}"]


def test_an_oversized_agents_md_is_refused_not_read(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("x" * 1_048_577)
    with pytest.raises(ModuleNotFoundError, match="larger than"):
        agents_block.read_agents(tmp_path)


def test_block_profiles_are_reused_only_within_a_walk_scope(tmp_path: Path) -> None:
    root = _repo(tmp_path, "")
    other = tmp_path / "tests"
    other.mkdir()
    _repo(other, "")
    (other / "pyproject.toml").unlink()
    plain = agents_block.block(root)
    without_python = agents_block.block(other)
    assert plain is not None
    assert without_python != plain
    with model.walk_cache():
        assert agents_block.block(root) == plain
        (root / "pyproject.toml").unlink()
        with model.walk_cache():
            assert agents_block.block(root) == plain
        assert agents_block.block(other) == without_python
    assert agents_block.block(root) != plain
