import hashlib
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import test_release_check as base
from tests.test_release_check import CATALOG, CHANGELOG, commit, git, write
from tools.consumer_replay import consumer_replay
from tools.release_blueprint import release_blueprint as rb
from tools.release_blueprint import release_guards, release_records, suite_reuse
from tools.release_blueprint import release_train as train
from tools.release_blueprint.release_context import Release, ReleaseStopError
from tools.tag_check import tag_check

GUARDS = ["corpus-diff", "consumer-smoke", "check-all", "replay"]
MARKS = ["corpus_diff", "consumer_smoke", "check-all", "consumer_replay"]
TAGS = ["blueprint-v0.26.1", "gate-runner-python-v0.5.0", "stream-proc-v0.22.0"]
hermetic_git = base.hermetic_git


def package(repo: Path, name: str, version: str, *deps: str) -> None:
    listed = ", ".join(f'"{dep}"' for dep in deps)
    write(repo, f"packages/{name}/pyproject.toml", f'[project]\nname = "{name}"\nversion = "{version}"\ndependencies = [{listed}]\n')
    write(repo, f"packages/{name}/src/{name.replace('-', '_')}/code.py", "X = 1\n")
    write(repo, f"catalog/{name}.toml", f'name = "{name}"\nrelease = "{name}-v{version}"\n')


@pytest.fixture
def shelf(tmp_path: Path) -> Path:
    remote, work = tmp_path / "remote.git", tmp_path / "shelf"
    git(tmp_path, "init", "-q", "--bare", "--initial-branch=main", str(remote))
    git(tmp_path, "init", "-q", "--initial-branch=main", str(work))
    package(work, "any-knowledge", "0.4.0")
    package(work, "stream-proc", "0.21.0")
    package(work, "gate-runner", "0.14.2", "stream-proc>=0.18.0,<1")
    package(work, "gate-runner-python", "0.4.3", "gate-runner>=0.1,<1", "stream-proc>=0.13.0,<1")
    package(work, "blueprint", "0.26.0", "any-knowledge>=0.4,<1")
    write(work, rb.CATALOG_ENTRY, CATALOG)
    write(work, "packages/blueprint/CHANGELOG.md", CHANGELOG)
    write(work, "packages/blueprint/changes/a-change.md", "- a change\n")
    write(work, "packages/blueprint/src/blueprint/shelf_sources.toml", "")
    write(work, "packages/gate-runner-python/CHANGELOG.md", "# c\n")
    write(work, "packages/gate-runner-python/changes/streams.md", "- streams\n")
    write(work, "packages/stream-proc/CHANGELOG.md", "# c\n\n- 0.21.0: old\n")
    write(work, "packages/stream-proc/changes/chunks.md", "- chunks\n")
    write(work, ".gitignore", ".blueprint-replay/\n")
    rb.emit_inventory(work)
    commit(work, "released")
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-q", "origin", "main")
    current = ["any-knowledge-v0.4.0", "stream-proc-v0.21.0", "gate-runner-v0.14.2", "gate-runner-python-v0.4.3", "blueprint-v0.26.0"]
    for tag in current:
        git(work, "tag", "-a", tag, "-m", tag)
    git(work, "push", "-q", "origin", *current)
    git(work, "switch", "-q", "-c", "release/next")
    write(work, "packages/stream-proc/src/stream_proc/code.py", "X = 2\n")
    write(work, "packages/gate-runner-python/src/gate_runner_python/code.py", "X = 2\n")
    write(work, "packages/gate-runner/src/gate_runner/code.py", '''# only a comment moved\nX = 1\n"""and a note"""\n''')
    commit(work, "work")
    return work


class Steps:
    def __init__(self, red: str = "", moves: str = "unchanged: 1 of 1 repos\n", *, record: bool = True) -> None:
        self.red, self.moves, self.record = red, moves, record
        self.ran: list[str] = []

    def __call__(self, argv: list[str], cwd: Path, log: Path) -> int:
        line = " ".join(argv)
        name = next((guard for guard, mark in zip(GUARDS, MARKS, strict=True) if mark in line), "")
        if not name:
            return 0
        if name == "check-all":
            assert "BLUEPRINT_RELEASE_CHAIN=blueprint-v0.26.1" in argv
        self.ran.append(name)
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(self.moves if name == "corpus-diff" else "", encoding="utf-8")
        if name == "replay" and self.record:
            green = self.red != "replay"
            consumer_replay.write_record(
                cwd,
                {
                    "sha": git(cwd, "rev-parse", "HEAD"),
                    "ref": "HEAD",
                    "version": "0.26.1",
                    "tag": "blueprint-v0.26.1",
                    "green": green,
                    "consumers": {"a2kay": {"steps": [], "flags": [] if green else ["just check exit 1"]}},
                    "at": "",
                },
            )
        return 1 if name == self.red else 0


def tags(repo: Path) -> set[str]:
    return set(git(repo, "tag", "--list").split())


def release(repo: Path, run: Callable[[list[str], Path, Path], int], *extra: str) -> int:
    return train.main(["0.26.1", "--repo", str(repo), *extra], run=run)


def main_is_green(repo: Path) -> bool:
    return tag_check.main(["--repo", str(repo), "--allow", str(repo / "none.toml")]) == 0


def test_dry_run_names_bumps_floors_steps_and_tags_and_changes_nothing(shelf: Path, capsys: pytest.CaptureFixture[str]) -> None:
    head, steps = git(shelf, "rev-parse", "HEAD"), Steps()
    assert release(shelf, steps, "--dry-run") == 0
    out = capsys.readouterr().out
    assert "stream-proc 0.21.0 -> 0.22.0" in out
    assert "gate-runner-python 0.4.3 -> 0.5.0" in out
    assert "gate-runner-python: stream-proc>=0.22.0" in out
    assert "gate-runner 0.14.2 ->" not in out
    assert [out.index(f"guard {name}") for name in GUARDS] == sorted(out.index(f"guard {name}") for name in GUARDS)
    assert all(f"tag {tag}" in out for tag in TAGS)
    assert steps.ran == []
    assert (git(shelf, "rev-parse", "HEAD"), git(shelf, "status", "--porcelain")) == (head, "")
    assert "blueprint-v0.26.1" not in tags(shelf)


def test_green_release_commits_tags_one_commit_and_pushes_nothing(shelf: Path, capsys: pytest.CaptureFixture[str]) -> None:
    remote_before, steps = git(shelf, "ls-remote", "origin"), Steps()
    assert release(shelf, steps) == 0
    assert steps.ran == GUARDS
    head = git(shelf, "rev-parse", "HEAD")
    assert {git(shelf, "rev-parse", f"{tag}^{{commit}}") for tag in TAGS} == {head}
    assert "gate-runner-v0.15.0" not in tags(shelf)
    floors = (shelf / "packages/gate-runner-python/pyproject.toml").read_text(encoding="utf-8")
    assert "stream-proc>=0.22.0,<1" in floors
    assert 'release = "stream-proc-v0.22.0"' in (shelf / "catalog/stream-proc.toml").read_text(encoding="utf-8")
    assert "## 0.22.0\n\n- chunks" in (shelf / "packages/stream-proc/CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.5.0" in (shelf / "packages/gate-runner-python/CHANGELOG.md").read_text(encoding="utf-8")
    assert not list((shelf / "packages/blueprint/changes").glob("*.md"))
    assert not list((shelf / "packages/gate-runner-python/changes").glob("*.md"))
    assert not list((shelf / "packages/stream-proc/changes").glob("*.md"))
    assert git(shelf, "ls-remote", "origin") == remote_before
    out = capsys.readouterr().out
    assert out.index(f"git push origin {' '.join(TAGS)}") < out.index("git push -u origin release/next")


def test_main_stays_green_from_tag_push_through_merge(shelf: Path) -> None:
    assert release(shelf, Steps()) == 0
    git(shelf, "push", "-q", "origin", *TAGS)
    assert main_is_green(shelf)
    git(shelf, "switch", "-q", "main")
    git(shelf, "merge", "-q", "--no-ff", "-m", "merge", "release/next")
    git(shelf, "push", "-q", "origin", "main")
    assert main_is_green(shelf)


@pytest.mark.parametrize("red", GUARDS)
def test_a_red_guard_stops_there_and_leaves_no_tag_and_main_green(shelf: Path, red: str, capsys: pytest.CaptureFixture[str]) -> None:
    remote_before, steps = git(shelf, "ls-remote", "origin"), Steps(red)
    assert release(shelf, steps) == 1
    assert steps.ran == GUARDS[: GUARDS.index(red) + 1]
    assert f"RED {red}" in capsys.readouterr().out
    assert not set(TAGS) & tags(shelf)
    assert git(shelf, "ls-remote", "origin") == remote_before
    assert main_is_green(shelf)


def test_a_replay_that_wrote_no_record_is_never_tagged(shelf: Path) -> None:
    with pytest.raises(SystemExit, match="no replay record"):
        release(shelf, Steps(record=False))
    assert not set(TAGS) & tags(shelf)


def test_rerun_after_a_fix_does_not_bump_twice(shelf: Path) -> None:
    assert release(shelf, Steps("check-all")) == 1
    bumped = git(shelf, "rev-parse", "HEAD")
    write(shelf, "packages/stream-proc/src/stream_proc/code.py", "X = 3\n")
    commit(shelf, "fix")
    assert release(shelf, Steps()) == 0
    assert git(shelf, "rev-parse", "HEAD^") == bumped
    assert set(TAGS) <= tags(shelf)
    again = Steps()
    assert release(shelf, again) == 0
    assert again.ran == []


def test_a_release_commit_that_fails_check_runs_no_guard(shelf: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert release(shelf, Steps("corpus-diff")) == 1
    write(shelf, "packages/blueprint/CHANGELOG.md", "# Changelog\n\n## 0.26.0\n\n- older\n")
    commit(shelf, "heading lost")
    steps = Steps()
    assert release(shelf, steps) == 1
    assert steps.ran == []
    assert "no `## 0.26.1` heading" in capsys.readouterr().out


def test_a_rerun_heals_an_inventory_that_a_fix_made_stale(shelf: Path) -> None:
    assert release(shelf, Steps("check-all")) == 1
    package(shelf, "any-other", "0.1.0")
    commit(shelf, "a package landed")
    assert release(shelf, Steps()) == 0


def test_the_same_command_with_a_chosen_version_runs_again(shelf: Path) -> None:
    assert release(shelf, Steps("check-all"), "--package", "stream-proc=0.21.1") == 1
    assert release(shelf, Steps(), "--package", "stream-proc=0.21.1") == 0


def test_an_older_version_is_refused_before_anything_is_edited(shelf: Path) -> None:
    assert train.main(["0.25.0", "--repo", str(shelf)], run=Steps()) == 1
    assert git(shelf, "status", "--porcelain") == ""


def test_a_step_is_heard_live_and_kept_in_its_log(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = tmp_path / "logs" / "step.log"
    assert train.run_step([sys.executable, "-c", "print('heard'); raise SystemExit(3)"], tmp_path, log) == 3
    assert "heard" in capsys.readouterr().out
    assert "heard" in log.read_text(encoding="utf-8")


@pytest.mark.parametrize(("guard", "seconds"), [("check-all", 14400.0), ("replay", 172800.0)])
def test_release_steps_keep_their_hang_limits_in_the_background_lane(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, guard: str, seconds: float
) -> None:
    seen: dict[str, object] = {}

    def run(_argv: list[str], **kwargs: object) -> SimpleNamespace:
        seen.update(kwargs)
        return SimpleNamespace(timed_out=None, returncode=0)

    monkeypatch.setattr(train.stream_proc, "run", run)
    assert train.run_step(list(dict(train.GUARDS)[guard]), tmp_path, tmp_path / "step.log") == 0
    assert seen["timeout"] == seconds
    env = seen["env"]
    assert isinstance(env, dict)
    assert env["GATE_BACKGROUND"] == "1"
    assert env["GATE_TEST_PRIORITY"] == "1"
    assert env["GATE_TEST_BUDGET"] == "strict"


def test_guards_run_where_their_tools_live_and_check_all_from_the_root_so_it_covers_the_tree(tmp_path: Path) -> None:
    write(tmp_path, "python/pyproject.toml", "[tool.uv.workspace]\nmembers = []\n")
    ran: list[Path] = []

    def heard(_argv: list[str], cwd: Path, _log: Path) -> int:
        ran.append(cwd)
        return 0

    release = Release(tmp_path, "origin", "0.1.0", heard)
    release_guards.run_guard(release, "consumer-smoke", ["true"], None)
    release_guards.run_guard(release, "check-all", ["true"], None)
    assert ran == [tmp_path / "python", tmp_path]


def test_a_row_that_now_fails_needs_the_digest_of_what_was_read(shelf: Path, capsys: pytest.CaptureFixture[str]) -> None:
    moves = "ogy: 3 -> 2 passing of 3\n  layout.x: passing -> failing\nunchanged: 0 of 1 repos\n"
    steps = Steps(moves=moves)
    assert release(shelf, steps) == 1
    assert steps.ran == ["corpus-diff"]
    digest = re.search(r"--accept-moves (\w+)", capsys.readouterr().out)
    assert digest
    assert release(shelf, Steps(moves=moves.replace("layout.x", "layout.y")), "--accept-moves", digest[1]) == 1
    assert release(shelf, Steps(moves=moves), "--accept-moves", digest[1]) == 1
    write(shelf, "packages/blueprint/changes/affected-repos.md", "Affected repos: ogy\n")
    commit(shelf, "name affected repo")
    assert release(shelf, Steps(moves=moves), "--accept-moves", digest[1]) == 0


def test_a_repo_corpus_diff_could_not_judge_is_red(shelf: Path) -> None:
    assert release(shelf, Steps(moves="ogy: not judged (engine failed or timed out)\n")) == 1


@pytest.mark.parametrize(
    ("before", "after"),
    [("not checked", "failing"), ("not set up", "failing"), ("failing", "passing"), ("passing", "absent")],
)
def test_every_verdict_move_requires_acknowledgement(tmp_path: Path, before: str, after: str) -> None:
    output = f"ogy: 0 -> 0 passing of 1\n  config.x: {before} -> {after}\n"
    release = Release(tmp_path, "origin", "1.0.0", Steps())
    with pytest.raises(ReleaseStopError, match=r"ogy: config\.x"):
        release_guards.judge_corpus(output, None, release)


def test_acknowledged_moves_require_affected_repos_in_the_release_changelog(shelf: Path) -> None:
    output = "ogy: 0 -> 1 passing of 1\n  x: failing -> passing\n"
    digest = hashlib.sha256(b"ogy: x: failing -> passing").hexdigest()[:12]
    log = shelf / "packages/blueprint/CHANGELOG.md"
    log.write_text("## 1.0.0\n\n- improved checks\n\n## 0.9.0\n\nAffected repos: ogy\n", encoding="utf-8")
    release = Release(shelf, "origin", "1.0.0", Steps())
    with pytest.raises(ReleaseStopError, match=r"Affected repos.*ogy"):
        release_guards.judge_corpus(output, digest, release)
    log.write_text("## 1.0.0\n\nAffected repos: ogy\n", encoding="utf-8")
    release_guards.judge_corpus(output, digest, release)
    assert release.record.deviations == ["accepted verdict change: ogy: x: failing -> passing"]


def test_verdict_changes_have_one_complete_line_per_repo() -> None:
    output = (
        "ogy: 1 -> 1 passing of 2\n  x: not checked -> failing\n  y: failing -> passing\n"
        "a2kay: 0 -> 1 passing of 1\n  z: absent -> passing\n"
    )
    moved, unjudged = release_guards.verdict_moves(output)
    assert moved == ["a2kay: z: absent -> passing", "ogy: x: not checked -> failing; y: failing -> passing"]
    assert unjudged == []


@pytest.mark.parametrize("red", ["", "consumer-smoke", "check-all", "replay"])
def test_release_records_guard_results_and_every_refusal(shelf: Path, red: str) -> None:
    assert release(shelf, Steps(red)) == bool(red)
    records = list((shelf / train.LOGS).glob("release-*.json"))
    assert len(records) == 1
    record = json.loads(records[0].read_text(encoding="utf-8"))
    assert record["corpus_diff"]["summary"] == "unchanged: 1 of 1 repos\n"
    assert record["smoke"]["a2kay"]["exit"] == (1 if red == "consumer-smoke" else 0)
    assert record["check_all"]["seconds"] >= 0
    assert record["deviations"] if red else record["deviations"] == []


def test_release_record_is_durable_before_any_tag(shelf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tagged = train.tag

    def tag(release: Release, found: train.Plan) -> None:
        paths = list((shelf / train.LOGS).glob("release-*.json"))
        assert len(paths) == 1
        assert json.loads(paths[0].read_text(encoding="utf-8"))["status"] == "verified"
        tagged(release, found)

    monkeypatch.setattr(train, "tag", tag)
    assert release(shelf, Steps()) == 0


def test_reused_check_all_is_named_in_the_release_record(shelf: Path) -> None:
    sha = git(shelf, "rev-parse", "HEAD")
    path = shelf / release_records.DIRECTORY / f"check-all-{sha}.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"sha": sha, "guard": "check-all", "argv": suite_reuse.CHECK_ALL}), encoding="utf-8")
    release = Release(shelf, "origin", "1.0.0", Steps())
    release_guards.guard(release, "check-all", [], None)
    assert release.record.check_all["source"] == sha
    assert release.record.check_all["status"] == "reused"
    assert release.record.deviations


def test_an_explicit_version_replaces_the_next_minor(shelf: Path) -> None:
    assert release(shelf, Steps(), "--package", "stream-proc=0.21.1") == 0
    assert "stream-proc-v0.21.1" in tags(shelf)


@pytest.mark.parametrize("state", ["main", "dirty", "behind"])
def test_a_tree_that_cannot_be_released_is_refused_before_any_step(shelf: Path, state: str) -> None:
    if state == "main":
        git(shelf, "switch", "-q", "main")
    if state == "dirty":
        write(shelf, "stray.txt", "x\n")
    if state == "behind":
        git(shelf, "switch", "-q", "main")
        write(shelf, "other.txt", "x\n")
        commit(shelf, "moved on")
        git(shelf, "push", "-q", "origin", "main")
        git(shelf, "switch", "-q", "release/next")
    steps = Steps()
    assert release(shelf, steps) == 1
    assert steps.ran == []
    assert git(shelf, "log", "-1", "--format=%s") != "release(blueprint): 0.26.1"
