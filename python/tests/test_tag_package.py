import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.tag_check import tag_check
from tools.tag_package import tag_package


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True, timeout=30).stdout.strip()


def manifest(repo: Path, name: str, version: str) -> None:
    (repo / "packages" / name).mkdir(parents=True, exist_ok=True)
    (repo / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    (repo / "packages" / name / "pyproject.toml").write_text(f'[project]\nname = "{name}"\nversion = "{version}"\n', encoding="utf-8")


def commit(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def release_pr(repo: Path, name: str, version: str) -> str:
    git(repo, "checkout", "-q", "-b", f"bump-{name}-{version}")
    manifest(repo, name, version)
    commit(repo, f"bump {name}")
    (repo / "NOTES").write_text(f"{name} {version}", encoding="utf-8")
    commit(repo, f"notes for {name} {version}")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", f"Merge pull request: {name} {version}", f"bump-{name}-{version}")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture(autouse=True)
def hermetic_git(monkeypatch: pytest.MonkeyPatch) -> None:
    _tag_identity(monkeypatch)


def _tag_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [n for n in os.environ if n.startswith("GIT_") and n != "GIT_CONFIG_GLOBAL"]:
        monkeypatch.delenv(name)
    for name, value in {
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }.items():
        monkeypatch.setenv(name, value)


def _release_history(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", "--initial-branch=main", str(remote)], check=True)
    git(tmp_path, "init", "-q", "--initial-branch=main", str(work))
    git(work, "remote", "add", "origin", str(remote))
    manifest(work, "a", "0.1.0")
    manifest(work, "b", "0.1.0")
    base = commit(work, "base")
    git(work, "tag", "-a", "-m", "r", "a-v0.1.0")
    git(work, "tag", "-a", "-m", "r", "b-v0.1.0")
    merges = {"base": base, "a": release_pr(work, "a", "0.2.0")}
    (work / "unrelated.txt").write_text("x", encoding="utf-8")
    commit(work, "unrelated")
    merges["b"] = release_pr(work, "b", "0.2.0")
    (work / "later.txt").write_text("y", encoding="utf-8")
    merges["later"] = commit(work, "a later unrelated commit")
    git(work, "push", "-q", "origin", "main", "a-v0.1.0", "b-v0.1.0")
    return work, merges


@pytest.fixture(scope="session")
def tag_history_seed(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, str]]:
    with pytest.MonkeyPatch.context() as patch:
        _tag_identity(patch)
        return _release_history(tmp_path_factory.mktemp("tag-history-seed"))


@pytest.fixture
def shelf(tmp_path: Path, tag_history_seed: tuple[Path, dict[str, str]]) -> tuple[Path, dict[str, str]]:
    seed, merges = tag_history_seed
    shutil.copytree(seed.parent / "remote.git", tmp_path / "remote.git")
    work = shutil.copytree(seed, tmp_path / "work")
    config = work / ".git" / "config"
    config.write_text(config.read_text().replace(str(seed.parent / "remote.git"), str(tmp_path / "remote.git")))
    return work, dict(merges)


def tagged_commit(repo: Path, tag: str) -> str:
    return git(repo, "rev-parse", f"{tag}^{{commit}}")


def test_the_tag_lands_on_the_merge_commit_that_introduced_the_version_not_on_head(shelf: tuple[Path, dict[str, str]]) -> None:
    work, merges = shelf
    assert tag_package.main(["a", "--repo", str(work), "--allow", str(work / "none.toml")]) == 0
    assert tagged_commit(work, "a-v0.2.0") == merges["a"]
    assert git(work, "cat-file", "-t", "a-v0.2.0") == "tag"
    assert git(work, "tag", "--list", "b-v0.2.0") == ""


def test_the_tag_passes_the_tag_only_push_check(shelf: tuple[Path, dict[str, str]]) -> None:
    work, _ = shelf
    tag_package.main(["a", "--repo", str(work), "--allow", str(work / "none.toml")])
    assert tag_check.pushed_problems(work, ["a-v0.2.0"], {}, tag_check.date(2026, 12, 20)) == []


def test_tag_refuses_the_introducing_commit_with_uncollected_notes(shelf: tuple[Path, dict[str, str]]) -> None:
    work, _ = shelf
    manifest(work, "a", "0.3.0")
    changes = work / "packages/a/changes"
    changes.mkdir(parents=True)
    (changes / "new.md").write_text("- not collected\n", encoding="utf-8")
    commit(work, "unfinished release")
    git(work, "push", "origin", "main")
    assert tag_package.main(["a", "--repo", str(work), "--allow", str(work / "none.toml")]) == 1
    assert git(work, "tag", "--list", "a-v0.3.0") == ""


def test_a_note_merged_beside_a_collected_release_waits_for_the_next_one(shelf: tuple[Path, dict[str, str]]) -> None:
    work, _ = shelf
    manifest(work, "a", "0.3.0")
    changes = work / "packages/a/changes"
    changes.mkdir(parents=True)
    (changes / "later.md").write_text("- next release\n", encoding="utf-8")
    (work / "packages/a/CHANGELOG.md").write_text("# Changelog\n\n## 0.3.0\n", encoding="utf-8")
    commit(work, "release beside a new note")
    git(work, "push", "origin", "main")
    assert tag_package.main(["a", "--repo", str(work), "--allow", str(work / "none.toml")]) == 0
    assert git(work, "tag", "--list", "a-v0.3.0").strip() == "a-v0.3.0"


def test_all_missing_tags_every_untagged_package_each_on_its_own_commit(shelf: tuple[Path, dict[str, str]]) -> None:
    work, merges = shelf
    assert tag_package.main(["--all-missing", "--repo", str(work), "--allow", str(work / "none.toml")]) == 0
    assert tagged_commit(work, "a-v0.2.0") == merges["a"]
    assert tagged_commit(work, "b-v0.2.0") == merges["b"]


def test_after_pushing_the_tags_tag_check_is_green(shelf: tuple[Path, dict[str, str]]) -> None:
    work, _ = shelf
    tag_package.main(["--all-missing", "--repo", str(work), "--allow", str(work / "none.toml")])
    git(work, "push", "-q", "origin", "a-v0.2.0", "b-v0.2.0")
    assert tag_check.main(["--repo", str(work), "--allow", str(work / "none.toml")]) == 0


def test_a_package_already_tagged_on_origin_is_skipped_and_its_tag_is_not_touched(
    shelf: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]
) -> None:
    work, merges = shelf
    git(work, "tag", "-a", "-m", "r", "a-v0.2.0", merges["base"])
    git(work, "push", "-q", "origin", "a-v0.2.0")
    assert tag_package.main(["a", "--repo", str(work), "--allow", str(work / "none.toml")]) == 0
    assert "a-v0.2.0: already on origin, skipped" in capsys.readouterr().err
    assert tagged_commit(work, "a-v0.2.0") == merges["base"]
    assert tag_package.main(["--all-missing", "--repo", str(work), "--allow", str(work / "none.toml")]) == 0
    assert tagged_commit(work, "b-v0.2.0") == merges["b"]


def test_nothing_missing_is_a_clean_no_op(shelf: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]) -> None:
    work, _ = shelf
    tag_package.main(["--all-missing", "--repo", str(work), "--allow", str(work / "none.toml")])
    git(work, "push", "-q", "origin", "a-v0.2.0", "b-v0.2.0")
    capsys.readouterr()
    assert tag_package.main(["--all-missing", "--repo", str(work), "--allow", str(work / "none.toml")]) == 0
    assert "nothing missing" in capsys.readouterr().err


def test_an_allowed_package_is_not_tagged_by_all_missing(shelf: tuple[Path, dict[str, str]]) -> None:
    work, merges = shelf
    allow = work / "allow.toml"
    allow.write_text('[allow]\na = "candidate, never released"\n', encoding="utf-8")
    assert tag_package.main(["--all-missing", "--repo", str(work), "--allow", str(allow)]) == 0
    assert git(work, "tag", "--list", "a-v0.2.0") == ""
    assert tagged_commit(work, "b-v0.2.0") == merges["b"]


def test_a_dirty_tree_refuses_and_tags_nothing(shelf: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]) -> None:
    work, _ = shelf
    (work / "packages" / "a" / "pyproject.toml").write_text("changed\n", encoding="utf-8")
    assert tag_package.main(["--all-missing", "--repo", str(work), "--allow", str(work / "none.toml")]) == 1
    assert "uncommitted changes" in capsys.readouterr().err
    assert git(work, "tag", "--list", "*-v0.2.0") == ""


def test_an_unknown_package_refuses(shelf: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]) -> None:
    work, _ = shelf
    assert tag_package.main(["nope", "--repo", str(work), "--allow", str(work / "none.toml")]) == 1
    assert "nope is not a package" in capsys.readouterr().err


def test_an_unreachable_origin_refuses_instead_of_guessing(shelf: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]) -> None:
    work, _ = shelf
    git(work, "remote", "set-url", "origin", str(work / "gone.git"))
    assert tag_package.main(["a", "--repo", str(work), "--allow", str(work / "none.toml")]) == 1
    assert "unreachable" in capsys.readouterr().err


def test_a_name_and_all_missing_together_is_a_usage_error() -> None:
    with pytest.raises(SystemExit):
        tag_package.main(["a", "--all-missing"])


def test_tag_checks_failure_line_ends_with_the_exact_command(
    shelf: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]
) -> None:
    work, _ = shelf
    assert tag_check.main(["--repo", str(work), "--allow", str(work / "none.toml")]) == 0
    err = capsys.readouterr().err
    assert f"a 0.2.0: no tag a-v0.2.0; fix: `python3 -I {tag_package.SELF} a` then `git push origin a-v0.2.0`" in err


def test_post_merge_tags_and_pushes_each_version_on_its_introducing_main_commit(shelf: tuple[Path, dict[str, str]]) -> None:
    work, merges = shelf
    assert tag_package.main(["--post-merge", "--repo", str(work)]) == 0
    for name in ("a", "b"):
        assert tagged_commit(work, f"{name}-v0.2.0") == merges[name]
        assert f"refs/tags/{name}-v0.2.0" in git(work, "ls-remote", "--tags", "origin")
    assert tag_package.main(["--post-merge", "--repo", str(work)]) == 0


@pytest.mark.parametrize("local_tag", ["", "blueprint-v1.0.0"])
def test_post_merge_excludes_blueprint_and_allowed_packages(shelf: tuple[Path, dict[str, str]], local_tag: str) -> None:
    work, _ = shelf
    manifest(work, "blueprint", "1.0.0")
    allow = work / ".config" / "tag-check" / "allow.toml"
    allow.parent.mkdir(parents=True)
    allow.write_text('[allow]\na = "not released"\n', encoding="utf-8")
    commit(work, "declare blueprint and allowance")
    git(work, "push", "-q", "origin", "main")
    if local_tag:
        git(work, "tag", local_tag)
    assert tag_package.main(["--post-merge", "--repo", str(work)]) == 0
    assert git(work, "tag", "--list", "blueprint-v*") == local_tag
    assert git(work, "tag", "--list", "a-v0.2.0") == ""
    listing = git(work, "ls-remote", "--tags", "origin")
    assert "blueprint-v" not in listing
    assert "a-v0.2.0" not in listing
    assert "b-v0.2.0" in listing


@pytest.mark.parametrize("state", ["feature", "detached", "ahead", "behind", "offline", "dirty"])
def test_post_merge_refuses_unverified_main(shelf: tuple[Path, dict[str, str]], state: str) -> None:
    work, merges = shelf
    if state == "feature":
        git(work, "checkout", "-q", "-b", "feature")
    elif state == "detached":
        git(work, "checkout", "-q", "--detach")
    elif state == "behind":
        git(work, "reset", "--hard", merges["b"])
    elif state == "offline":
        git(work, "remote", "set-url", "origin", str(work / "gone.git"))
    else:
        manifest(work, "a", "0.3.0")
        if state == "ahead":
            commit(work, "not on main yet")
    tag_package.main(["--post-merge", "--repo", str(work)])
    assert git(work, "tag", "--list", "*-v0.2.0") == ""


def test_post_merge_never_pushes_an_existing_local_tag(shelf: tuple[Path, dict[str, str]]) -> None:
    work, merges = shelf
    git(work, "tag", "a-v0.2.0", merges["base"])
    assert tag_package.main(["--post-merge", "--repo", str(work)]) == 1
    assert tagged_commit(work, "a-v0.2.0") == merges["base"]
    assert "refs/tags/a-v0.2.0" not in git(work, "ls-remote", "--tags", "origin")


def test_an_explicit_allowed_package_is_refused(shelf: tuple[Path, dict[str, str]]) -> None:
    work, _ = shelf
    allow = work / "allow.toml"
    allow.write_text('[allow]\na = "not released"\n', encoding="utf-8")
    assert tag_package.main(["a", "--repo", str(work), "--allow", str(allow)]) == 1
    assert git(work, "tag", "--list", "a-v0.2.0") == ""


def test_post_merge_reports_a_failed_push_and_leaves_the_local_tag_for_inspection(
    shelf: tuple[Path, dict[str, str]], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work, merges = shelf
    original = tag_package.tag_check.git

    def refuse_push(repo: Path, *args: str) -> str | None:
        return None if args[0] == "push" else original(repo, *args)

    monkeypatch.setattr(tag_package.tag_check, "git", refuse_push)
    assert tag_package.main(["--post-merge", "--repo", str(work)]) == 1
    assert "push failed" in capsys.readouterr().err
    assert tagged_commit(work, "a-v0.2.0") == merges["a"]
    assert "refs/tags/a-v0.2.0" not in git(work, "ls-remote", "--tags", "origin")


def test_release_commits_are_found_across_a_workspace_move(shelf: tuple[Path, dict[str, str]]) -> None:
    work, merges = shelf
    (work / "packages").rename(work / "python")
    (work / "pyproject.toml").rename(work / "python" / "pyproject.toml")
    (work / "python" / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["*"]\nexclude = ["tests", "tools"]\n')
    commit(work, "move workspace")
    (work / "python" / "a" / "pyproject.toml").write_text('[project]\nname = "a"\nversion = "0.3.0"\n')
    released = commit(work, "release after move")
    assert tag_package.introducing_commit(work, "HEAD", "a", "0.1.0") == merges["base"]
    assert tag_package.introducing_commit(work, "HEAD", "a", "0.2.0") == merges["a"]
    assert tag_package.introducing_commit(work, "HEAD", "a", "0.3.0") == released
