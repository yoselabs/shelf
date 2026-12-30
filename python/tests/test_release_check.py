import subprocess
from pathlib import Path

import pytest
from blueprint.release_inventory import Inventory, build_inventory

from tools.release_blueprint import release_blueprint as rb


@pytest.fixture(autouse=True)
def replayed(monkeypatch: pytest.MonkeyPatch) -> None:

    def no_problem(repo: Path, sha: str) -> None:
        pass

    monkeypatch.setattr(rb.consumer_replay, "record_problem", no_problem)


PYPROJECT = '[project]\nname = "blueprint"\nversion = "0.26.0"\n'
CATALOG = 'name = "blueprint"\nrelease = "blueprint-v0.26.0"\ncapability = "x"\n'
CHANGELOG = "# Changelog\n\n## 0.26.0\n\n- older\n"


def nothing(argv: list[str], cwd: Path) -> None:
    pass


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True, timeout=30).stdout.strip()


def write(repo: Path, path: str, text: str) -> None:
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(text, encoding="utf-8")
    if not (rb.workspace_root(repo) / "pyproject.toml").exists():
        (repo / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')


def commit(repo: Path, message: str) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


@pytest.fixture(autouse=True)
def hermetic_git(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def release(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    work = tmp_path / "shelf"
    subprocess.run(["git", "init", "-q", "--bare", "--initial-branch=main", str(remote)], check=True)
    write(work, "packages/blueprint/pyproject.toml", PYPROJECT)
    write(work, "packages/blueprint/CHANGELOG.md", CHANGELOG)
    write(work, "packages/blueprint/changes/a-change.md", "- a change\n")
    write(work, rb.CATALOG_ENTRY, CATALOG)
    write(work, "packages/blueprint/src/blueprint/shelf_sources.toml", "")
    write(work, "packages/child/pyproject.toml", '[project]\nname="child"\nversion="1"\n')
    git(work, "init", "-q", "--initial-branch=main")
    git(work, "remote", "add", "origin", str(remote))
    commit(work, "base")
    rb.bump(work, "0.26.1", run=nothing)
    commit(work, "release 0.26.1")
    git(work, "push", "-q", "origin", "main")
    return work


def test_a_finished_release_commit_is_ready_and_check_changes_nothing(release: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert rb.check(release, "0.26.1") == []
    assert rb.main(["check", "0.26.1", "--repo", str(release)]) == 0
    assert "ready to tag blueprint-v0.26.1" in capsys.readouterr().out
    assert git(release, "status", "--porcelain") == ""
    assert git(release, "tag", "--list") == ""


def test_a_release_with_leftover_fragments_is_refused(release: Path) -> None:
    write(release, "packages/blueprint/changes/late.md", "- late change\n")
    commit(release, "late note")
    assert any("uncollected" in problem for problem in rb.check(release, "0.26.1"))
    with pytest.raises(SystemExit, match="uncollected"):
        rb.tag(release, "0.26.1")


def test_a_package_that_moved_after_emit_is_caught_before_the_tag_with_the_fix(release: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(release, "packages/child/pyproject.toml", '[project]\nname="child"\nversion="2"\n')
    commit(release, "child moved after emit")
    assert rb.main(["check", "0.26.1", "--repo", str(release)]) == 1
    err = capsys.readouterr().err
    assert "committed release inventory is stale" in err
    assert "child: changed version" in err
    assert "`uv run python -I tools/release_blueprint/release_blueprint.py emit`" in err
    assert git(release, "tag", "--list") == ""


def test_every_failure_is_listed_at_once_each_naming_its_fix(release: Path) -> None:
    write(release, "packages/blueprint/CHANGELOG.md", "# Changelog\n\n## 0.26.0\n\n- older\n")
    commit(release, "changelog lost its heading")
    write(release, "packages/blueprint/src/blueprint/data/release_inventory.json", "stale edit\n")
    problems = rb.check(release, "0.26.1")
    text = "\n".join(problems)
    assert any("uncommitted" in line and "git add -A" in line for line in problems)
    assert any("no `## 0.26.1` heading" in line and "bump 0.26.1" in line for line in problems)
    assert len(problems) >= 2, text


def test_a_version_head_does_not_declare_names_the_bump_command(release: Path) -> None:
    problems = rb.check(release, "0.27.0")
    assert any("HEAD declares blueprint 0.26.1, not 0.27.0" in line and "bump 0.27.0" in line for line in problems)


def test_a_tag_that_exists_locally_or_on_origin_is_a_failure(release: Path) -> None:
    git(release, "tag", "-a", "blueprint-v0.26.1", "-m", "r")
    assert any("already exists locally" in line for line in rb.check(release, "0.26.1"))
    git(release, "push", "-q", "origin", "blueprint-v0.26.1")
    git(release, "tag", "-d", "blueprint-v0.26.1")
    assert any("already exists on origin" in line for line in rb.check(release, "0.26.1"))


def test_an_unreachable_origin_is_a_failure_not_a_pass(release: Path) -> None:
    git(release, "remote", "set-url", "origin", str(release / "no-such-remote"))
    assert any("cannot ask origin" in line for line in rb.check(release, "0.26.1"))


def test_tag_refusal_for_a_stale_inventory_names_the_emit_command(release: Path) -> None:
    write(release, "packages/child/pyproject.toml", '[project]\nname="child"\nversion="2"\n')
    commit(release, "child moved after emit")
    with pytest.raises(SystemExit, match=r"fix: `uv run python -I tools/release_blueprint/release_blueprint.py emit`"):
        rb.tag(release, "0.26.1")
    assert git(release, "tag", "--list") == ""


def test_tag_refusal_for_another_version_names_the_bump_command(release: Path) -> None:
    with pytest.raises(SystemExit, match=r"fix: `uv run python -I tools/release_blueprint/release_blueprint.py bump 0\.27\.0`"):
        rb.tag(release, "0.27.0")


def test_bump_leaves_a_fresh_inventory_even_when_a_package_moved_and_emit_is_its_last_step(tmp_path: Path) -> None:
    repo = tmp_path / "shelf"
    write(repo, "packages/blueprint/pyproject.toml", PYPROJECT)
    write(repo, "packages/blueprint/CHANGELOG.md", CHANGELOG)
    write(repo, rb.CATALOG_ENTRY, CATALOG)
    write(repo, "packages/blueprint/src/blueprint/shelf_sources.toml", "")
    write(repo, "packages/child/pyproject.toml", '[project]\nname="child"\nversion="1"\n')
    rb.emit_inventory(repo)
    write(repo, "packages/child/pyproject.toml", '[project]\nname="child"\nversion="9"\n')
    before_each_command: list[bytes] = []
    rb.bump(repo, "0.26.1", run=lambda argv, cwd: before_each_command.append((rb.blueprint_file(repo, rb.INVENTORY)).read_bytes()))
    recorded = Inventory.from_json((rb.blueprint_file(repo, rb.INVENTORY)).read_text(encoding="utf-8"))
    manifests = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8") for p in repo.glob("packages/*/pyproject.toml")}
    assert recorded == build_inventory(manifests, {}, removal_map="")
    assert {row.name: row.version for row in recorded.packages} == {"blueprint": "0.26.1", "child": "9"}
    assert len(set(before_each_command)) == 1, "the inventory changed while commands were still running: emit was not last"
