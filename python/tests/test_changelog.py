from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_release_check import commit, git, hermetic_git, write
from tools.changelog import changelog
from tools.changelog.__main__ import main
from tools.workspace import member_paths

__all__ = ["hermetic_git"]


def test_independent_changes_touch_only_their_own_fragments_then_release_collects_both(tmp_path: Path) -> None:
    log = tmp_path / "CHANGELOG.md"
    history = "# Changelog\n\n## 1.0.0\n\n- old\n"
    log.write_text(history, encoding="utf-8")
    changes = tmp_path / "changes"
    changes.mkdir()
    (changes / "first.md").write_text("- first\n  continued\n", encoding="utf-8")
    assert log.read_text(encoding="utf-8") == history
    (changes / "second.md").write_text("- second\n", encoding="utf-8")
    assert log.read_text(encoding="utf-8") == history
    changelog.collect(tmp_path, "1.1.0")
    assert log.read_text(encoding="utf-8") == "# Changelog\n\n## 1.1.0\n\n- first\n  continued\n\n- second\n\n## 1.0.0\n\n- old\n"
    assert list(changes.iterdir()) == []
    before = log.read_bytes()
    changelog.collect(tmp_path, "1.1.0")
    assert log.read_bytes() == before
    (changes / "fix.md").write_text("- fix after a refused release\n", encoding="utf-8")
    changelog.collect(tmp_path, "1.1.0")
    assert log.read_text(encoding="utf-8").count("## 1.1.0") == 1
    assert "- fix after a refused release" in log.read_text(encoding="utf-8")


@pytest.mark.parametrize("text", ["## Unreleased\n\n- old way\n", "- unreleased: old way\n"])
def test_handwritten_unreleased_is_refused_without_consuming_fragments(tmp_path: Path, text: str) -> None:
    (tmp_path / "CHANGELOG.md").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="changes/"):
        changelog.collect(tmp_path, "1.1.0")
    assert (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8") == text


def test_empty_fragment_refuses_before_writing_or_deleting_anything(tmp_path: Path) -> None:
    changes = tmp_path / "changes"
    changes.mkdir()
    (changes / "a.md").write_text("- keep\n", encoding="utf-8")
    (changes / "b.md").write_text("\n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty"):
        changelog.collect(tmp_path, "1.1.0")
    assert not (tmp_path / "CHANGELOG.md").exists()
    assert len(list(changes.iterdir())) == 2


def test_a_fragment_cannot_introduce_a_release_heading(tmp_path: Path) -> None:
    changes = tmp_path / "changes"
    changes.mkdir()
    (changes / "new.md").write_text("## Unreleased\n\n- note\n", encoding="utf-8")
    with pytest.raises(ValueError, match="heading"):
        changelog.collect(tmp_path, "1.1.0")
    assert not (tmp_path / "CHANGELOG.md").exists()
    assert (changes / "new.md").is_file()


def test_flat_release_history_stays_below_the_collected_version(tmp_path: Path) -> None:
    log = tmp_path / "CHANGELOG.md"
    log.write_text("# Changelog\n\n- 1.0.0: old\n", encoding="utf-8")
    changes = tmp_path / "changes"
    changes.mkdir()
    (changes / "new.md").write_text("- Unreleased: new\n", encoding="utf-8")
    changelog.collect(tmp_path, "1.1.0")
    assert log.read_text(encoding="utf-8") == "# Changelog\n\n## 1.1.0\n\n- 1.1.0: new\n\n- 1.0.0: old\n"


def test_packages_keep_pending_notes_only_in_fragments() -> None:
    root = Path(__file__).resolve().parents[1]
    for directory in member_paths(root).values():
        log = root / directory / "CHANGELOG.md"
        if log.is_file():
            changelog.validate(log.read_text(encoding="utf-8"))


def test_collector_help_changes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as result:
        main(["--help"])
    assert result.value.code == 0
    assert list(tmp_path.iterdir()) == []


def test_two_branches_adding_notes_merge_without_editing_the_changelog(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q", "--initial-branch=main")
    history = "# Changelog\n\n## 1.0.0\n\n- old\n"
    write(tmp_path, "CHANGELOG.md", history)
    commit(tmp_path, "base")
    git(tmp_path, "switch", "-c", "first")
    write(tmp_path, "changes/first.md", "- first\n")
    commit(tmp_path, "first")
    git(tmp_path, "switch", "main")
    git(tmp_path, "switch", "-c", "second")
    write(tmp_path, "changes/second.md", "- second\n")
    commit(tmp_path, "second")
    git(tmp_path, "merge", "--no-edit", "first")
    assert (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8") == history
    changelog.collect(tmp_path, "1.1.0")
    text = (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "- first" in text
    assert "- second" in text
