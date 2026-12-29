import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tools.tag_check import tag_check

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]


def run(cwd: Path, *args: str) -> None:
    subprocess.run([*GIT, *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    (work / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    for name, version in (("a", "0.1.0"), ("b", "0.2.0")):
        (work / "packages" / name).mkdir(parents=True)
        (work / "packages" / name / "pyproject.toml").write_text(f'[project]\nname = "{name}"\nversion = "{version}"\n', encoding="utf-8")
    run(work, "add", "-A")
    run(work, "commit", "-qm", "init")
    run(work, "remote", "add", "origin", str(remote))
    run(work, "push", "-q", "origin", "main")
    return work


def check(repo: Path, allow: str = "", today: str = "2026-12-01") -> int:
    allow_file = repo / "allow.toml"
    allow_file.write_text(allow, encoding="utf-8")
    return tag_check.main(["--repo", str(repo), "--allow", str(allow_file), "--today", today])


def tag(repo: Path, name: str) -> None:
    run(repo, "tag", name)
    run(repo, "push", "-q", "origin", name)


def test_untagged_versions_outside_the_branch_warn_and_name_the_missing_tag(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert check(repo) == 0
    err = capsys.readouterr().err
    assert "tag-check: warning:" in err
    assert "a 0.1.0: no tag a-v0.1.0" in err
    assert "b 0.2.0: no tag b-v0.2.0" in err


def test_a_pushed_tag_satisfies_its_package(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tag(repo, "a-v0.1.0")
    assert check(repo) == 0
    err = capsys.readouterr().err
    assert "a 0.1.0" not in err
    assert "b-v0.2.0" in err


def test_all_tagged_passes(repo: Path) -> None:
    tag(repo, "a-v0.1.0")
    tag(repo, "b-v0.2.0")
    assert check(repo) == 0


def test_a_local_only_tag_does_not_count(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(repo, "tag", "a-v0.1.0")
    run(repo, "tag", "b-v0.2.0")
    assert check(repo) == 0
    assert "no tag a-v0.1.0" in capsys.readouterr().err


def test_an_allowed_package_passes(repo: Path) -> None:
    tag(repo, "a-v0.1.0")
    assert check(repo, '[allow]\nb = "candidate, never released"\n') == 0


def test_a_stale_allowance_outside_the_branch_warns(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tag(repo, "a-v0.1.0")
    tag(repo, "b-v0.2.0")
    assert check(repo, '[allow]\nb = "was pending"\nghost = "gone"\n') == 0
    err = capsys.readouterr().err
    assert "b 0.2.0 is tagged; delete its entry" in err
    assert "ghost is not a package" in err


def test_the_branch_checked_is_the_released_one_not_the_working_branch(repo: Path) -> None:
    tag(repo, "a-v0.1.0")
    tag(repo, "b-v0.2.0")
    run(repo, "checkout", "-q", "-b", "feature")
    (repo / "packages" / "a" / "pyproject.toml").write_text('[project]\nname = "a"\nversion = "0.2.0"\n', encoding="utf-8")
    run(repo, "commit", "-qam", "bump on a feature branch")
    assert check(repo) == 0


def test_no_released_branch_checks_nothing(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    subprocess.run(["git", "init", "-q", "-b", "main", str(empty)], check=True)
    assert tag_check.main(["--repo", str(empty)]) == 0


def test_a_bad_tag_outside_the_branch_warns(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tag(repo, "a-v0.1.0")
    tag(repo, "b-v0.2.0")
    (repo / "packages" / "a" / "pyproject.toml").write_text('[project]\nname = "a"\nversion = "0.2.0"\n', encoding="utf-8")
    run(repo, "commit", "-aqm", "bump")
    tag(repo, "a-v0.3.0")
    run(repo, "push", "-q", "origin", "main")
    assert check(repo) == 0
    assert "tag a-v0.3.0 points at a commit that declares 0.2.0" in capsys.readouterr().err


def test_a_bad_tag_can_be_allowed_and_an_unrelated_stale_entry_warns(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tag(repo, "a-v0.1.0")
    tag(repo, "b-v0.2.0")
    run(repo, "tag", "b-v0.9.0")
    run(repo, "push", "-q", "origin", "b-v0.9.0")
    assert check(repo) == 0
    assert check(repo, '[mismatched-tag]\n"b-v0.9.0" = "cut early"\n') == 0
    capsys.readouterr()
    assert check(repo, '[mismatched-tag]\n"b-v0.9.0" = "cut early"\n"a-v0.1.0" = "fine"\n') == 0
    assert "a-v0.1.0 is not mismatched" in capsys.readouterr().err


_DATED = '[allow]\nb = { reason = "candidate, never released", until = 2026-12-01 }\n'


def test_a_dated_allowance_holds_through_its_last_day(repo: Path) -> None:
    tag(repo, "a-v0.1.0")
    assert check(repo, _DATED, today="2026-12-01") == 0


def test_an_unrelated_expired_allowance_warns_and_names_the_package(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tag(repo, "a-v0.1.0")
    assert check(repo, _DATED, today="2026-12-02") == 0
    assert "b 0.2.0 ran out on 2026-12-01" in capsys.readouterr().err


def test_an_unrelated_expired_bad_tag_allowance_warns(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tag(repo, "a-v0.1.0")
    tag(repo, "b-v0.2.0")
    tag(repo, "b-v0.9.0")
    entry = '[mismatched-tag]\n"b-v0.9.0" = { reason = "cut early", until = 2026-12-01 }\n'
    assert check(repo, entry, today="2026-12-01") == 0
    assert check(repo, entry, today="2026-12-02") == 0
    assert "[mismatched-tag] b-v0.9.0 ran out on 2026-12-01" in capsys.readouterr().err


def test_a_check_that_read_only_local_tags_passes_but_marks_the_gate_unjudged(repo: Path) -> None:
    from gate_runner.state import UNJUDGED  # noqa: PLC0415

    run(repo, "remote", "set-url", "origin", str(repo / "nowhere.git"))
    run(repo, "tag", "a-v0.1.0")
    run(repo, "tag", "b-v0.2.0")
    assert check(repo) == 0
    assert (repo / ".git" / UNJUDGED).is_file()


def test_checking_tags_does_not_fetch_or_change_refs(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original = tag_check.git

    def read_only(root: Path, *args: str) -> str | None:
        assert args[0] != "fetch"
        return original(root, *args)

    monkeypatch.setattr(tag_check, "git", read_only)
    assert check(repo) == 0


def test_changed_untagged_packages_fail_and_other_packages_warn(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(repo, "checkout", "-q", "-b", "feature")
    (repo / "packages" / "a" / "code.py").write_text("value = 1\n", encoding="utf-8")
    run(repo, "add", "packages/a/code.py")
    run(repo, "commit", "-qm", "change a")
    assert check(repo) == 1
    err = capsys.readouterr().err
    assert "tag-check: a 0.1.0: no tag" in err
    assert "tag-check: warning: b 0.2.0: no tag" in err
    tag(repo, "a-v0.1.0")
    assert check(repo) == 0


def test_a_stale_branch_does_not_own_changes_made_only_on_main(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(repo, "checkout", "-q", "-b", "feature")
    (repo / "notes").write_text("branch\n", encoding="utf-8")
    run(repo, "add", "notes")
    run(repo, "commit", "-qm", "notes")
    run(repo, "checkout", "-q", "main")
    (repo / "packages" / "b" / "code.py").write_text("value = 1\n", encoding="utf-8")
    run(repo, "add", "packages/b/code.py")
    run(repo, "commit", "-qm", "change b on main")
    run(repo, "push", "-q", "origin", "main")
    run(repo, "checkout", "-q", "feature")
    assert check(repo) == 0
    assert "warning: b 0.2.0" in capsys.readouterr().err


def test_a_new_bad_tag_for_a_changed_package_still_blocks(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tag(repo, "a-v0.1.0")
    run(repo, "checkout", "-q", "-b", "feature")
    (repo / "packages" / "a" / "code.py").write_text("value = 1\n", encoding="utf-8")
    run(repo, "add", "packages/a/code.py")
    run(repo, "commit", "-qm", "change a")
    tag(repo, "a-v9.0.0")
    assert check(repo) == 1
    assert "tag a-v9.0.0 points at" in capsys.readouterr().err


def test_an_expired_allowance_for_a_changed_package_still_blocks(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(repo, "checkout", "-q", "-b", "feature")
    (repo / "packages" / "b" / "code.py").write_text("value = 1\n", encoding="utf-8")
    run(repo, "add", "packages/b/code.py")
    run(repo, "commit", "-qm", "change b")
    assert check(repo, _DATED, today="2026-12-02") == 1
    assert "tag-check: allow.toml: b 0.2.0 ran out on 2026-12-01" in capsys.readouterr().err


def test_uncommitted_package_changes_are_judged_before_the_commit(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (repo / "packages" / "a" / "code.py").write_text("value = 1\n", encoding="utf-8")
    assert check(repo) == 1
    assert "tag-check: a 0.1.0: no tag" in capsys.readouterr().err


def test_versions_resolve_members_in_each_revision_without_using_current_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    trees = {
        "old": {
            "pyproject.toml": '[tool.uv.workspace]\nmembers = ["packages/*"]\n',
            "packages/demo/pyproject.toml": '[project]\nname = "demo"\nversion = "1.0.0"\n',
        },
        "new": {
            "python/pyproject.toml": '[tool.uv.workspace]\nmembers = ["*"]\nexclude = ["skip"]\n',
            "python/demo/pyproject.toml": '[project]\nname = "demo"\nversion = "2.0.0"\n',
            "python/skip/pyproject.toml": '[project]\nname = "skip"\nversion = "3.0.0"\n',
        },
    }

    def read_git(repo: Path, *args: str) -> str:
        if args[0] == "ls-tree":
            return "\n".join(trees[args[args.index("--name-only") + 1]]) + "\n"
        if args[0] == "show":
            rev, path = args[1].split(":", 1)
            return trees[rev].get(path, "")
        raise AssertionError(args)

    monkeypatch.setattr(tag_check, "git", read_git)

    def batch(argv: list[str], **kwargs: object) -> SimpleNamespace:
        assert argv == ["git", "cat-file", "--batch"]
        wanted = kwargs["input"]
        assert isinstance(wanted, bytes)
        bodies = []
        for reference in wanted.decode().splitlines():
            rev, path = reference.split(":", 1)
            body = trees[rev][path].encode()
            bodies.append(f"oid blob {len(body)}\n".encode() + body + b"\n")
        return SimpleNamespace(stdout=b"".join(bodies))

    with patch("subprocess.run", side_effect=batch):
        assert tag_check.versions(tmp_path, "new") == {"demo": "2.0.0"}
        assert tag_check.versions_at(tmp_path, [("old", "demo"), ("new", "demo")]) == {("old", "demo"): "1.0.0", ("new", "demo"): "2.0.0"}
