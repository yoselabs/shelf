from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest
from blueprint import receipt, receipt_report, shelf_sources, status, upgrade_steps, verification
from blueprint.errors import BlueprintError

from packages.blueprint.tests.apply_plan_support import fake_the_cli_tools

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


def test_the_receipt_is_sorted_one_entry_per_line_and_reads_back(tmp_path: Path) -> None:
    _record(tmp_path, {"z.txt": "z\n", "a.txt": "a\n"}, write=receipt.MERGED)
    lines = (tmp_path / receipt.FILE).read_text(encoding="utf-8").splitlines()
    entries = [line for line in lines if not line.startswith(("#", "["))]
    assert [line.split(" = ")[0] for line in entries] == ['"a.txt"', '"z.txt"']
    assert receipt.load(tmp_path)["a.txt"] == receipt.Entry("a.txt", _sha("a\n"), "init.write-files", "1.0.0", receipt.MERGED)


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


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)


def _a_repo_apply_writes_to(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    repo.write("pyproject.toml", _PY + _PIN)
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write(".claude/settings.json", '{"permissions": {"allow": ["Bash(ls)"]}}\n')
    repo.commit()


def _approve(repo: Repo) -> int:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    return status.apply(repo.root, repo.env, status.build(repo.root, repo.env, planned.run, planned.fixable).digest)


@pytest.mark.slow(budget=60, reason="two complete plan/apply cycles prove receipt idempotence; loaded Linux measured 47.8 CPU s")
def test_apply_records_every_file_it_wrote_and_a_second_apply_leaves_the_receipt_byte_identical(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _a_repo_apply_writes_to(repo, monkeypatch)
    _approve(repo)
    recorded = receipt.load(repo.root)
    assert recorded[".claude/settings.json"].write == receipt.MERGED
    assert recorded[".claude/settings.json"].row.startswith("agents.")
    assert recorded["pyproject.toml"].row in {"init.write-files", "upgrade.shelf-pins"}
    assert all(entry.sha256 == receipt.digest(repo.root, rel) for rel, entry in recorded.items())
    first = (repo.root / receipt.FILE).read_bytes()
    repo.commit()
    _approve(repo)
    assert (repo.root / receipt.FILE).read_bytes() == first


@pytest.mark.slow(budget=70, reason="plan, apply and verify a real repo before classifying edits; loaded Linux measured 54.6 CPU s")
def test_a_hand_edit_after_apply_is_edited_and_a_deleted_file_is_deleted(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _a_repo_apply_writes_to(repo, monkeypatch)
    _approve(repo)
    created = next(rel for rel, entry in receipt.load(repo.root).items() if entry.write == receipt.CREATED)
    other = next(rel for rel, entry in receipt.load(repo.root).items() if rel != created and entry.write == receipt.CREATED)
    (repo.root / created).write_text("by hand\n", encoding="utf-8")
    (repo.root / other).unlink()
    found = receipt.classify(repo.root, {})
    assert (found[created], found[other]) == ("edited", "deleted")


@pytest.mark.slow(budget=40, reason="plan a real repo and roll back a failed apply; loaded Linux measured 29.3 CPU s")
def test_a_failed_apply_leaves_the_receipt_as_it_was(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _a_repo_apply_writes_to(repo, monkeypatch)
    _record(repo.root, {"old.txt": "old\n"})
    before = (repo.root / receipt.FILE).read_bytes()

    def dead_index(argv: tuple[str, ...], **_kwargs: object) -> None:
        message = f"{' '.join(argv)}: no route to the index"
        raise BlueprintError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", dead_index)
    assert _approve(repo) != 0
    assert (repo.root / receipt.FILE).read_bytes() == before


def test_a_receipt_written_before_a_failed_verification_is_taken_back_with_the_other_files(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _a_repo_apply_writes_to(repo, monkeypatch)

    def cannot_verify(*_args: object, **_kwargs: object) -> None:
        message = "the audit cannot run"
        raise BlueprintError(message)

    monkeypatch.setattr(verification, "once", cannot_verify)
    assert _approve(repo) != 0
    assert not (repo.root / receipt.FILE).exists()
