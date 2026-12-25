"""The release script: the blueprint version files bumped together, and no tag without the version commit."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from blueprint.release_inventory import Inventory, build_inventory

from tools.release_blueprint import release_blueprint as rb


@pytest.fixture(autouse=True)
def replayed(monkeypatch: pytest.MonkeyPatch) -> None:
    """The replay gate has its own tests (test_release_requires_replay.py): these tests are about the other refusals."""

    def no_problem(repo: Path, sha: str) -> None:
        """Every commit has its record here."""

    monkeypatch.setattr(rb.consumer_replay, "record_problem", no_problem)


PYPROJECT = '[project]\nname = "blueprint"\nversion = "0.26.0"\n'
CATALOG = 'name = "blueprint"\nrelease = "blueprint-v0.26.0"\ncapability = "x"\n'
CHANGELOG = "# Changelog\n\n## Unreleased\n\n- a change\n\n## 0.26.0\n\n- older\n"


def committed_repo(monkeypatch: pytest.MonkeyPatch, repo: Path, *, dirty: bool) -> list[tuple[str, ...]]:
    """Freeze committed bytes independently of later working tree edits, at the Git boundary."""
    files = {path.relative_to(repo).as_posix(): path.read_text(encoding="utf-8") for path in repo.rglob("*") if path.is_file()}
    calls: list[tuple[str, ...]] = []

    def fake_git(cwd: Path, *args: str) -> str:
        assert cwd == repo
        calls.append(args)
        match args:
            case ("rev-parse", "HEAD"):
                return "frozen-commit"
            case ("show", reference):
                revision, path = reference.split(":", 1)
                assert revision in {"HEAD", "frozen-commit"}
                return files[path]
            case ("ls-tree", "-r", "--name-only", "frozen-commit", "--", "packages"):
                return "\n".join(sorted(files))
            case ("status", "--porcelain", "--", *_):
                return " M " + rb.INVENTORY if dirty else ""
            case ("tag", "-a", *_):
                return ""
            case _:
                raise AssertionError(args)

    monkeypatch.setattr(rb, "git", fake_git)
    return calls


def manifest_repo(tmp_path: Path, changelog: str = CHANGELOG) -> Path:
    repo = tmp_path / "shelf"
    (repo / "packages" / "blueprint").mkdir(parents=True)
    (repo / "catalog").mkdir()
    (repo / "packages" / "blueprint" / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (repo / "packages" / "blueprint" / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    (repo / "catalog" / "blueprint.toml").write_text(CATALOG, encoding="utf-8")
    policy = repo / "packages/blueprint/src/blueprint/shelf_sources.toml"
    policy.parent.mkdir(parents=True)
    policy.write_text("", encoding="utf-8")
    return repo


def test_bump_edits_the_three_files_then_runs_the_lock_and_the_projection(tmp_path: Path) -> None:
    repo = manifest_repo(tmp_path)
    ran: list[list[str]] = []
    rb.bump(repo, "0.26.1", run=lambda argv, cwd: ran.append(argv))
    assert 'version = "0.26.1"' in (repo / "packages/blueprint/pyproject.toml").read_text(encoding="utf-8")
    assert 'release = "blueprint-v0.26.1"' in (repo / "catalog/blueprint.toml").read_text(encoding="utf-8")
    log = (repo / "packages/blueprint/CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.26.1\n\n- a change" in log
    assert "## Unreleased" not in log
    assert ["uv", "lock"] in ran
    assert ["uv", "run", "python", "tools/catalog/catalog.py"] in ran
    assert ran.index(["uv", "lock"]) < ran.index(["python3", "-I", "tools/tool_versions/tool_versions.py"])
    assert rb.TOOL_VERSIONS in rb.VERSION_FILES
    inventory = Inventory.from_json((repo / rb.INVENTORY).read_text(encoding="utf-8"))
    assert inventory.packages[0].version == "0.26.1"
    assert rb.INVENTORY in rb.VERSION_FILES


def test_bump_adds_a_heading_when_the_changelog_has_no_unreleased(tmp_path: Path) -> None:
    repo = manifest_repo(tmp_path, "# Changelog\n\n## 0.26.0\n\n- older\n")
    rb.bump(repo, "0.26.1", run=lambda argv, cwd: None)
    assert (repo / "packages/blueprint/CHANGELOG.md").read_text(encoding="utf-8").startswith("# Changelog\n\n## 0.26.1\n\n## 0.26.0")


@pytest.mark.parametrize("version", ["0.26.0", "0.25.9", "1.0", "x"])
def test_bump_refuses_a_version_that_is_not_newer_or_not_semver(tmp_path: Path, version: str) -> None:
    repo = manifest_repo(tmp_path)
    with pytest.raises(SystemExit):
        rb.bump(repo, version, run=lambda argv, cwd: None)
    assert (repo / "packages/blueprint/pyproject.toml").read_text(encoding="utf-8") == PYPROJECT


def test_tag_refuses_while_the_version_is_not_committed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = manifest_repo(tmp_path)
    rb.bump(repo, "0.26.1", run=lambda argv, cwd: None)
    calls = committed_repo(monkeypatch, repo, dirty=True)
    with pytest.raises(SystemExit, match="commit"):
        rb.tag(repo, "0.26.1")
    assert not any(call[0] == "tag" for call in calls)


def test_tag_refuses_when_head_declares_another_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = manifest_repo(tmp_path)
    calls = committed_repo(monkeypatch, repo, dirty=False)
    with pytest.raises(SystemExit, match=r"0\.26\.0"):
        rb.tag(repo, "0.26.1")
    assert not any(call[0] == "tag" for call in calls)


def test_tag_cuts_an_annotated_tag_on_a_committed_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = manifest_repo(tmp_path)
    rb.bump(repo, "0.26.1", run=lambda argv, cwd: None)
    calls = committed_repo(monkeypatch, repo, dirty=False)
    # Tag freshness belongs to the commit, even if other working manifests differ.
    sibling = repo / "packages/working/pyproject.toml"
    sibling.parent.mkdir()
    sibling.write_text('[project]\nname="working"\nversion="1"\n', encoding="utf-8")
    rb.tag(repo, "0.26.1")
    assert ("tag", "-a", "blueprint-v0.26.1", "frozen-commit", "-m", "blueprint 0.26.1") in calls


def test_tag_refuses_manifest_changes_merged_after_the_bump(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = manifest_repo(tmp_path)
    sibling = repo / "packages/child/pyproject.toml"
    sibling.parent.mkdir()
    sibling.write_text('[project]\nname="child"\nversion="1"\n', encoding="utf-8")
    rb.bump(repo, "0.26.1", run=lambda argv, cwd: None)
    sibling.write_text(sibling.read_text(encoding="utf-8") + 'dependencies=["new"]\n', encoding="utf-8")
    calls = committed_repo(monkeypatch, repo, dirty=False)
    # A matching working inventory must not hide the stale committed one.
    rb.emit_inventory(repo)
    with pytest.raises(SystemExit, match="stale") as error:
        rb.tag(repo, "0.26.1")
    assert "child" in str(error.value) and "emit" in str(error.value)
    assert not any(call[0] == "tag" for call in calls)


def test_help_exits_zero_and_prints_usage() -> None:
    done = subprocess.run(
        [sys.executable, "-I", "tools/release_blueprint/release_blueprint.py", "--help"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0
    assert "usage" in done.stdout


def test_emit_inventory_includes_sibling_edges_and_release_policy(tmp_path: Path) -> None:
    repo = manifest_repo(tmp_path)
    sibling = repo / "packages/child/pyproject.toml"
    sibling.parent.mkdir()
    sibling.write_text('[project]\nname="child"\nversion="2"\ndependencies=["leaf"]\n', encoding="utf-8")
    (repo / rb.POLICY).write_text('[renamed]\nold="child"\n', encoding="utf-8")
    rb.emit_inventory(repo)
    actual = (repo / rb.INVENTORY).read_text(encoding="utf-8")
    expected = build_inventory(
        {path.relative_to(repo).as_posix(): path.read_text(encoding="utf-8") for path in repo.glob("packages/*/pyproject.toml")},
        {},
        removal_map=(repo / rb.POLICY).read_text(encoding="utf-8"),
    )
    assert Inventory.from_json(actual) == expected
    rb.emit_inventory(repo)
    assert (repo / rb.INVENTORY).read_text(encoding="utf-8") == actual == expected.to_json() + "\n"


def test_emit_command_refreshes_only_the_inventory(tmp_path: Path) -> None:
    repo = manifest_repo(tmp_path)
    before = {path: path.read_bytes() for path in (repo / rb.PYPROJECT, repo / rb.CHANGELOG, repo / rb.CATALOG_ENTRY)}
    assert rb.main(["emit", "--repo", str(repo)]) == 0
    assert all(path.read_bytes() == data for path, data in before.items())
    assert Inventory.from_json((repo / rb.INVENTORY).read_text(encoding="utf-8")).packages[0].version == "0.26.0"


@pytest.mark.parametrize("policy", ["", '[removed]\nchild={at="1",use="blueprint"}\n'])
def test_emission_refuses_unrecorded_removals_without_replacing_previous_data(tmp_path: Path, policy: str) -> None:
    repo = manifest_repo(tmp_path)
    sibling = repo / "packages/child/pyproject.toml"
    sibling.parent.mkdir()
    sibling.write_text('[project]\nname="child"\nversion="1"\n', encoding="utf-8")
    rb.emit_inventory(repo)
    previous = (repo / rb.INVENTORY).read_bytes()
    sibling.unlink()
    (repo / rb.POLICY).write_text(policy, encoding="utf-8")
    if policy:
        rb.emit_inventory(repo)
        assert b'"child":' not in (repo / rb.INVENTORY).read_bytes()
    else:
        with pytest.raises(SystemExit, match=r"child.*absent"):
            rb.emit_inventory(repo)
        assert (repo / rb.INVENTORY).read_bytes() == previous


@pytest.mark.parametrize("policy", ['[renamed]\nold="missing"', '[removed]\nblueprint={at="1",use="other"}'])
def test_emission_rejects_invalid_live_policy_without_a_previous_inventory(tmp_path: Path, policy: str) -> None:
    repo = manifest_repo(tmp_path)
    (repo / rb.POLICY).write_text(policy, encoding="utf-8")
    with pytest.raises(SystemExit, match="inventory"):
        rb.emit_inventory(repo)
    assert not (repo / rb.INVENTORY).exists()


def fixture_git(repo: Path, *args: str) -> str:
    """Run Git only inside an isolated test repository."""
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True, timeout=30).stdout.strip()


@pytest.fixture
def real_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in tuple(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    for name, value in {
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "Release Test",
        "GIT_AUTHOR_EMAIL": "release@example.invalid",
        "GIT_COMMITTER_NAME": "Release Test",
        "GIT_COMMITTER_EMAIL": "release@example.invalid",
        "GIT_AUTHOR_DATE": "2026-01-01T00:00:00+00:00",
        "GIT_COMMITTER_DATE": "2026-01-01T00:00:00+00:00",
    }.items():
        monkeypatch.setenv(name, value)
    repo = manifest_repo(tmp_path)
    sibling = repo / "packages/child/pyproject.toml"
    sibling.parent.mkdir()
    sibling.write_text('[project]\nname="child"\nversion="1"\n', encoding="utf-8")
    fixture_git(repo, "init", "--template=", "--initial-branch=main")
    fixture_git(repo, "add", ".")
    rb.bump(repo, "0.26.1", run=lambda argv, cwd: None)
    fixture_git(repo, "add", ".")
    fixture_git(repo, "commit", "-m", "release fixture")
    return repo


def test_real_git_tag_is_annotated_and_points_to_the_version_commit(real_repo: Path) -> None:
    commit = fixture_git(real_repo, "rev-parse", "HEAD")
    rb.tag(real_repo, "0.26.1")
    assert fixture_git(real_repo, "cat-file", "-t", "blueprint-v0.26.1") == "tag"
    assert fixture_git(real_repo, "rev-parse", "blueprint-v0.26.1^{commit}") == commit


@pytest.mark.parametrize("working_edit", ["none", "manifest", "inventory"])
def test_real_git_tag_refuses_stale_committed_inventory(real_repo: Path, working_edit: str) -> None:
    sibling = real_repo / "packages/child/pyproject.toml"
    original = sibling.read_text(encoding="utf-8")
    sibling.write_text(original + 'dependencies=["new"]\n', encoding="utf-8")
    fixture_git(real_repo, "add", ".")
    fixture_git(real_repo, "commit", "-m", "change child dependencies without emitting")
    if working_edit == "manifest":
        # The working manifests now match the recorded inventory, but HEAD is stale.
        sibling.write_text(original, encoding="utf-8")
    elif working_edit == "inventory":
        # The working inventory now matches HEAD, but its recorded inventory is stale.
        rb.emit_inventory(real_repo)
    with pytest.raises(SystemExit) as error:
        rb.tag(real_repo, "0.26.1")
    message = str(error.value)
    if working_edit == "inventory":
        assert "uncommitted" in message and rb.INVENTORY in message
    else:
        assert "child: changed dependencies" in message
        assert "uv run python -I tools/release_blueprint/release_blueprint.py emit" in message
    assert fixture_git(real_repo, "tag", "--list") == ""


def test_emit_ignores_untracked_package_in_git_repository(real_repo: Path) -> None:
    sibling = real_repo / "packages/untracked/pyproject.toml"
    sibling.parent.mkdir()
    sibling.write_text('[project]\nname="untracked"\nversion="1"\n', encoding="utf-8")
    rb.emit_inventory(real_repo)
    stored = Inventory.from_json((real_repo / rb.INVENTORY).read_text(encoding="utf-8"))
    assert {row.name for row in stored.packages} == {"blueprint", "child"}
    rb.tag(real_repo, "0.26.1")


@pytest.mark.parametrize(
    "corrupt", ["<<<<<<< HEAD\n=======\n>>>>>>> other", '{"packages":{}}', '{"packages":[],"policy":{"renamed":[],"removed":[]}}']
)
def test_emit_regenerates_unreadable_previous_inventory(tmp_path: Path, capsys: pytest.CaptureFixture[str], corrupt: str) -> None:
    repo = manifest_repo(tmp_path)
    (repo / rb.INVENTORY).parent.mkdir(parents=True)
    (repo / rb.INVENTORY).write_text(corrupt, encoding="utf-8")
    with pytest.raises((TypeError, ValueError)) as error:
        Inventory.from_json(corrupt)
    rb.emit_inventory(repo)
    assert Inventory.from_json((repo / rb.INVENTORY).read_text(encoding="utf-8")).packages[0].name == "blueprint"
    warning = capsys.readouterr().err
    assert "previous inventory unreadable: " in warning
    assert "; removal check skipped" in warning
    assert str(error.value) in warning


@pytest.mark.parametrize(
    "corrupt", ["<<<<<<< HEAD\n=======\n>>>>>>> other", '{"packages":{}}', '{"packages":[],"policy":{"renamed":[],"removed":[]}}']
)
def test_real_git_tag_refuses_unreadable_inventory(real_repo: Path, corrupt: str) -> None:
    (real_repo / rb.INVENTORY).write_text(corrupt, encoding="utf-8")
    fixture_git(real_repo, "add", ".")
    fixture_git(real_repo, "commit", "-m", "unreadable inventory")
    with pytest.raises(SystemExit, match=r"committed release inventory unreadable: .+") as error:
        rb.tag(real_repo, "0.26.1")
    assert isinstance(error.value.__cause__, TypeError | ValueError)
    assert str(error.value.__cause__) in str(error.value)
    assert fixture_git(real_repo, "tag", "--list") == ""
