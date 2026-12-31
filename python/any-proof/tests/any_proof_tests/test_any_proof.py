from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from any_proof import (
    ABSENT_EXIT,
    ABSENT_WORDS,
    EvidenceError,
    Found,
    Kind,
    Point,
    PointStatus,
    RunResult,
    Setup,
    State,
    Waiver,
    capture,
    latest,
    stale_items,
    status,
)
from any_proof.testing import Fake, git, shot

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from any_proof import GitRepo

SHOT = ("render",)


def _tip(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD")


def _point(
    acceptance: str = "A1",
    *,
    kind: Kind = Kind.screenshot,
    scope: tuple[str, ...] = (),
    before: bool = False,
    before_may_be_absent: bool = False,
) -> Point:
    return Point(acceptance, kind, SHOT, scope, before, before_may_be_absent)


def _states(
    found: Found | None, points: Sequence[Point], repo: GitRepo, tip: str, waivers: Sequence[Waiver] = ()
) -> dict[str, PointStatus]:
    return {s.acceptance: s for s in status(found, points, repo, tip, waivers)}


def test_a_point_nobody_proved_is_unproven(gitrepo: GitRepo, repo: Path) -> None:
    result = _states(None, [_point()], gitrepo, _tip(repo))
    assert result["A1"].state is State.unproven


def test_a_proven_item_records_what_made_it(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    tip = _tip(repo)
    evidence = capture("F1", tip, [_point()], Setup(gitrepo, tmp_path / "ev", runner=Fake(shot())))
    item = evidence.items[0]
    assert (item.command, item.exit, item.commit, item.tree, item.status) == (SHOT, 0, tip, gitrepo.tree(tip), State.proven)
    shot_art = next(a for a in item.artifacts if a.mime == "image/png")
    assert (shot_art.role, shot_art.case, shot_art.viewport) == ("after", "default", "1280x800")
    saved = json.loads((tmp_path / "ev" / "F1" / tip / "evidence.json").read_text())
    assert saved["schema"] == "yose.evidence/1"


def test_fresh_proof_is_proven_and_a_new_tree_makes_it_stale(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    tip = _tip(repo)
    root = tmp_path / "ev"
    evidence = capture("F1", tip, [_point()], Setup(gitrepo, root, runner=Fake(shot())))
    directory = root / "F1" / tip
    assert _states(Found(directory, evidence), [_point()], gitrepo, tip)["A1"].state is State.proven
    (repo / "docs.txt").write_text("more")
    git(repo, "commit", "-q", "-am", "later")
    later = _tip(repo)
    result = _states(Found(directory, evidence), [_point()], gitrepo, later)["A1"]
    assert result.state is State.stale
    assert stale_items(evidence, [_point()], gitrepo, later) == ["E1"]


def test_a_watched_path_that_did_not_change_keeps_the_proof_fresh(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    tip = _tip(repo)
    root = tmp_path / "ev"
    point = _point(scope=("src",))
    evidence = capture("F1", tip, [point], Setup(gitrepo, root, runner=Fake(shot())))
    (repo / "docs.txt").write_text("more")
    git(repo, "commit", "-q", "-am", "docs only")
    assert _states(Found(root / "F1" / tip, evidence), [point], gitrepo, _tip(repo))["A1"].state is State.proven
    (repo / "src" / "a.txt").write_text("three")
    git(repo, "commit", "-q", "-am", "src")
    assert _states(Found(root / "F1" / tip, evidence), [point], gitrepo, _tip(repo))["A1"].state is State.stale


def test_only_stale_points_are_taken_again(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    root = tmp_path / "ev"
    watched = _point("A1", scope=("src",))
    unwatched = _point("A2", scope=("docs.txt",))
    capture("F1", _tip(repo), [watched, unwatched], Setup(gitrepo, root, runner=Fake(shot())))
    (repo / "src" / "a.txt").write_text("three")
    git(repo, "commit", "-q", "-am", "src")
    fake = Fake(shot())
    evidence = capture("F1", _tip(repo), [watched, unwatched], Setup(gitrepo, root, runner=fake))
    assert len(fake.calls) == 1
    carried = {i.acceptance: i.carried for i in evidence.items}
    assert carried["A1"] is None
    assert carried["A2"] is not None
    assert carried["A2"]["commit"] != _tip(repo)
    directory = root / "F1" / _tip(repo)
    assert _states(Found(directory, evidence), [watched, unwatched], gitrepo, _tip(repo))["A2"].state is State.proven


def test_before_is_taken_at_the_merge_base_and_after_at_the_tip(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    tip = _tip(repo)
    fake = Fake(shot())
    evidence = capture("F1", tip, [_point(before=True)], Setup(gitrepo, tmp_path / "ev", runner=fake))
    base = git(repo, "merge-base", tip, "main")
    assert fake.calls == [("before", base), ("after", tip)]
    roles = {a.role for a in evidence.items[0].artifacts if a.mime == "image/png"}
    assert roles == {"before", "after"}
    assert evidence.base == base


def test_a_missing_before_is_recorded_when_allowed_and_fails_otherwise(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    def handler(argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> RunResult:
        if env["EVIDENCE_PHASE"] == "before":
            return RunResult(ABSENT_EXIT, "", "no such page\n")
        return shot()(argv, cwd, env)

    tip = _tip(repo)
    allowed = capture("F1", tip, [_point(before=True, before_may_be_absent=True)], Setup(gitrepo, tmp_path / "a", runner=Fake(handler)))
    absent = next(a for a in allowed.items[0].artifacts if a.role == "before")
    assert allowed.items[0].status is State.proven
    assert (tmp_path / "a" / "F1" / tip / absent.path).read_text() == ABSENT_WORDS
    refused = capture("F1", tip, [_point(before=True)], Setup(gitrepo, tmp_path / "b", runner=Fake(handler)))
    assert refused.items[0].status is State.failed


def test_a_changed_or_missing_file_is_not_proof(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    tip = _tip(repo)
    root = tmp_path / "ev"
    evidence = capture("F1", tip, [_point()], Setup(gitrepo, root, runner=Fake(shot())))
    png = next(a for a in evidence.items[0].artifacts if a.mime == "image/png")
    target = root / "F1" / tip / png.path
    target.write_bytes(b"swapped")
    assert _states(Found(root / "F1" / tip, evidence), [_point()], gitrepo, tip)["A1"].state is State.failed
    target.unlink()
    assert _states(Found(root / "F1" / tip, evidence), [_point()], gitrepo, tip)["A1"].state is State.failed


def test_a_changed_recipe_makes_old_proof_stale(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    tip = _tip(repo)
    root = tmp_path / "ev"
    evidence = capture("F1", tip, [_point()], Setup(gitrepo, root, runner=Fake(shot())))
    other = Point("A1", Kind.screenshot, ("render", "--other"))
    assert _states(Found(root / "F1" / tip, evidence), [other], gitrepo, tip)["A1"].state is State.stale


def test_a_waiver_never_stands_in_for_proof(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    tip = _tip(repo)
    root = tmp_path / "ev"
    evidence = capture("F1", tip, [_point("A1"), _point("A2")], Setup(gitrepo, root, runner=Fake(shot())))
    waivers = [Waiver("A1", "fine"), Waiver("A3", "skip it")]
    result = _states(Found(root / "F1" / tip, evidence), [_point("A1"), _point("A2"), _point("A3")], gitrepo, tip, waivers)
    assert result["A1"].state is State.proven
    assert result["A3"].state is State.waived
    assert result["A3"].waiver is not None
    assert result["A3"].reasons == ("no proof has been made",)


def test_a_screenshot_command_that_makes_no_image_fails(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    quiet = Fake(lambda *_: RunResult(0, "", "ok\n"))
    evidence = capture("F1", _tip(repo), [_point()], Setup(gitrepo, tmp_path / "ev", runner=quiet))
    assert evidence.items[0].status is State.failed
    assert "no image" in evidence.items[0].summary


def test_an_empty_or_escaping_artifact_is_refused(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    def handler(argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> RunResult:
        out = Path(env["EVIDENCE_OUT"])
        (out / "empty.png").write_bytes(b"")
        (tmp_path / "outside.png").write_bytes(b"data")
        return RunResult(0, "empty.png\n../../../../../outside.png\n", "")

    evidence = capture("F1", _tip(repo), [_point()], Setup(gitrepo, tmp_path / "ev", runner=Fake(handler)))
    item = evidence.items[0]
    assert item.status is State.failed
    assert "empty" in item.summary
    assert "outside" in item.summary
    assert not [a for a in item.artifacts if a.mime == "image/png"]


def test_a_command_that_exits_non_zero_or_times_out_is_failed(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    tip = _tip(repo)
    broke = capture("F1", tip, [_point(kind=Kind.test)], Setup(gitrepo, tmp_path / "a", runner=Fake(lambda *_: RunResult(2, "", "boom\n"))))
    assert broke.items[0].status is State.failed
    slow = capture(
        "F1", tip, [_point(kind=Kind.test)], Setup(gitrepo, tmp_path / "b", runner=Fake(lambda *_: RunResult(None, "", "", timed_out=True)))
    )
    assert "timed out" in slow.items[0].summary


def _junit(passed: int, failed: int) -> Callable[[Sequence[str], Path, Mapping[str, str]], RunResult]:
    def handler(argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> RunResult:
        del argv, cwd
        cases = "".join(f'<testcase classname="t" name="ok{i}"/>' for i in range(passed))
        cases += "".join(f'<testcase classname="t" name="bad{i}"><failure/></testcase>' for i in range(failed))
        (Path(env["EVIDENCE_REPORTS"]) / "junit.xml").write_text(f"<testsuite>{cases}</testsuite>", encoding="utf-8")
        return RunResult(0 if not failed else 1, "", "")

    return handler


def test_a_test_point_is_proven_by_counted_passing_tests(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    evidence = capture("F1", _tip(repo), [_point(kind=Kind.test)], Setup(gitrepo, tmp_path / "ev", runner=Fake(_junit(3, 0))))
    item = evidence.items[0]
    assert item.status is State.proven
    assert item.receipt == {"tests": {"passed": 3, "failed": 0, "skipped": 0}}
    assert item.summary == "3 passed, 0 failed, 0 skipped"


def test_a_test_point_that_counted_nothing_or_a_failure_is_not_proven(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    clean_exit_nothing_read = Fake(lambda *_: RunResult(0, "", "ok\n"))
    nothing = capture("F1", _tip(repo), [_point(kind=Kind.test)], Setup(gitrepo, tmp_path / "a", runner=clean_exit_nothing_read))
    assert nothing.items[0].status is State.failed
    assert "no passing test" in nothing.items[0].summary
    failing = capture("F1", _tip(repo), [_point(kind=Kind.test)], Setup(gitrepo, tmp_path / "b", runner=Fake(_junit(2, 1))))
    assert failing.items[0].status is State.failed
    assert "1 tests failed" in failing.items[0].summary


def test_a_command_point_needs_only_a_clean_exit(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    ok = Fake(lambda *_: RunResult(0, "", "built 4 files\n"))
    evidence = capture("F1", _tip(repo), [_point(kind=Kind.command)], Setup(gitrepo, tmp_path / "ev", runner=ok))
    assert evidence.items[0].status is State.proven
    assert evidence.items[0].summary == "built 4 files"
    assert evidence.items[0].receipt == {}


def test_a_look_point_waits_for_a_person(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    tip = _tip(repo)
    point = Point("A9", Kind.look)
    fake = Fake(shot())
    evidence = capture("F1", tip, [point], Setup(gitrepo, tmp_path / "ev", runner=fake))
    assert fake.calls == []
    assert _states(Found(tmp_path / "ev" / "F1" / tip, evidence), [point], gitrepo, tip)["A9"].state is State.needs_look


def test_a_point_with_no_command_or_a_repeated_id_is_refused(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no command"):
        capture("F1", _tip(repo), [Point("A1", Kind.test)], Setup(gitrepo, tmp_path / "ev", runner=Fake(shot())))
    with pytest.raises(ValueError, match="twice"):
        capture("F1", _tip(repo), [_point(), _point()], Setup(gitrepo, tmp_path / "ev", runner=Fake(shot())))


def test_latest_finds_the_newest_evidence(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    root = tmp_path / "ev"
    assert latest(root, "F1") is None
    capture("F1", _tip(repo), [_point()], Setup(gitrepo, root, runner=Fake(shot())))
    found = latest(root, "F1")
    assert found is not None
    assert found.evidence.tip == _tip(repo)


def test_a_broken_before_command_is_not_taken_for_a_missing_page(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    def handler(argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> RunResult:
        if env["EVIDENCE_PHASE"] == "before":
            return RunResult(1, "", "crash\n")
        return shot()(argv, cwd, env)

    point = _point(before=True, before_may_be_absent=True)
    evidence = capture("F1", _tip(repo), [point], Setup(gitrepo, tmp_path / "ev", runner=Fake(handler)))
    assert evidence.items[0].status is State.failed


def test_artifacts_carry_a_label_and_inline_text(gitrepo: GitRepo, repo: Path, tmp_path: Path) -> None:
    point = _point(before=True, before_may_be_absent=True)

    def handler(argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> RunResult:
        if env["EVIDENCE_PHASE"] == "before":
            return RunResult(ABSENT_EXIT, "", "")
        return shot()(argv, cwd, env)

    evidence = capture("F1", _tip(repo), [point], Setup(gitrepo, tmp_path / "ev", runner=Fake(handler)))
    arts = evidence.items[0].artifacts
    picture = next(a for a in arts if a.mime == "image/png")
    absent = next(a for a in arts if a.role == "before")
    assert picture.label
    assert absent.text == ABSENT_WORDS
    assert absent.label


def test_unreadable_evidence_is_an_error_not_an_empty_result(tmp_path: Path) -> None:
    folder = tmp_path / "ev" / "F1" / "abc"
    folder.mkdir(parents=True)
    (folder / "evidence.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(EvidenceError):
        latest(tmp_path / "ev", "F1")
    (folder / "evidence.json").write_text("[]", encoding="utf-8")
    with pytest.raises(EvidenceError):
        latest(tmp_path / "ev", "F1")
