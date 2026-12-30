from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest
from blueprint.errors import BlueprintError
from python.blueprint.tests.apply_plan_support import fake_the_cli_tools, tree_digest

from blueprint import apply as row_fixes
from blueprint import apply_write, receipt, receipt_report, runner, shelf_sources, verification

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _record(root: Path, files: dict[str, str], write: str = receipt.CREATED) -> None:
    entries = [receipt.Entry(rel, _sha(text), "init.write-files", "1.0.0", write) for rel, text in files.items()]
    (root / receipt.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / receipt.FILE).write_text(receipt.text(entries), encoding="utf-8")


def test_each_recorded_file_is_current_stale_edited_or_deleted(tmp_path: Path) -> None:
    written = {"same.txt": "v1\n", "older.txt": "v1\n", "hand.txt": "v1\n", "gone.txt": "v1\n", "caught-up.txt": "v1\n"}
    _record(tmp_path, written)
    for rel, text in {"same.txt": "v1\n", "older.txt": "v1\n", "hand.txt": "mine\n", "caught-up.txt": "v2\n"}.items():
        (tmp_path / rel).write_text(text, encoding="utf-8")
    fresh = {"same.txt": _sha("v1\n"), "older.txt": _sha("v2\n"), "hand.txt": _sha("v2\n"), "caught-up.txt": _sha("v2\n")}
    assert receipt.classify(tmp_path, fresh) == {
        "same.txt": "current",
        "older.txt": "stale",
        "hand.txt": "edited",
        "gone.txt": "deleted",
        "caught-up.txt": "current",
    }


def test_without_a_fresh_render_a_file_is_current_or_edited_by_the_receipt_alone(tmp_path: Path) -> None:
    _record(tmp_path, {"a.txt": "v1\n", "b.txt": "v1\n"})
    (tmp_path / "a.txt").write_text("v1\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("mine\n", encoding="utf-8")
    assert receipt.classify(tmp_path, {}) == {"a.txt": "current", "b.txt": "edited"}


def test_lines_are_counted_by_owner_from_the_receipt(tmp_path: Path) -> None:
    _record(tmp_path, {"gen.txt": "a\nb\n", "hand.txt": "a\n"})
    (tmp_path / "gen.txt").write_text("a\nb\n", encoding="utf-8")
    (tmp_path / "hand.txt").write_text("a\nb\nc\n", encoding="utf-8")
    (tmp_path / "mine.txt").write_text("x\n", encoding="utf-8")
    standings = receipt.classify(tmp_path, {})
    found = receipt_report.measure(tmp_path, ("gen.txt", "hand.txt", "mine.txt"), standings)
    assert found == receipt_report.Measure(generated=2, edited=3, merged=0, hand_set=1)


_PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
_PIN = '[tool.uv.sources]\nany-agent = {git="https://github.com/yoselabs/shelf", subdirectory="packages/any-agent", tag="blueprint-v0"}\n'


@pytest.fixture
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)


def _a_repo_apply_writes_to(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    repo.write("pyproject.toml", _PY + '[dependency-groups]\ndev = ["blueprint"]\n' + _PIN)
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write(".claude/settings.json", '{"permissions": {"allow": ["Bash(ls)"]}}\n')
    repo.commit()


def _apply(repo: Repo) -> int:
    planned = runner.run(repo.root, env=repo.env)
    changes = apply_write.Changes(row_fixes.fixes(repo.root, repo.env, planned.rows))
    return apply_write.write_plan(repo.root, repo.env, frozenset(), changes, {}).code


@pytest.mark.usefixtures("_the_cli_runs_with_the_repos_fake_tools")
def test_apply_records_every_file_it_wrote_and_a_second_apply_leaves_the_receipt_byte_identical(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _a_repo_apply_writes_to(repo, monkeypatch)
    _apply(repo)
    recorded = receipt.load(repo.root)
    assert recorded[".claude/settings.json"].write == receipt.MERGED
    assert recorded[".claude/settings.json"].row.startswith("agents.")
    assert recorded["pyproject.toml"].row in {"init.write-files", "upgrade.shelf-pins"}
    assert all(entry.sha256 == receipt.digest(repo.root, rel) for rel, entry in recorded.items())
    first = (repo.root / receipt.FILE).read_bytes()
    repo.commit()
    before = tree_digest(repo.root)
    _apply(repo)
    assert tree_digest(repo.root) == before
    assert (repo.root / receipt.FILE).read_bytes() == first


@pytest.mark.usefixtures("_the_cli_runs_with_the_repos_fake_tools")
def test_a_receipt_written_before_a_failed_verification_is_taken_back_with_the_other_files(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _a_repo_apply_writes_to(repo, monkeypatch)
    _record(repo.root, {"old.txt": "old\n"})
    before = tree_digest(repo.root)

    def cannot_verify(*_args: object, **_kwargs: object) -> None:
        message = "the audit cannot run"
        raise BlueprintError(message)

    monkeypatch.setattr(verification, "once", cannot_verify)
    assert apply_write.write_plan(repo.root, repo.env, frozenset(), apply_write.Changes({}), {}).code != 0
    assert tree_digest(repo.root) == before
