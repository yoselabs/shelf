"""The GitHub adapter through the one contract, over an in-memory ``gh``; a real throwaway repository in the opt-in lane."""

from __future__ import annotations

import json
import os

import pytest

from any_tracker import Item, TrackerError, apply, plan
from any_tracker.github import GitHubTracker, gh_cli
from any_tracker.testing import FakeGitHub, Rig, tracker_contract

LABEL = "kb"


def item(key: str = "kb:a") -> Item:
    return Item(key, "Alpha", "body\n\nmore", (LABEL,), acceptance="alpha holds")


def test_the_adapter_over_the_in_memory_gh_meets_the_contract() -> None:
    tracker_contract(lambda: FakeGitHub().rig(LABEL))


def test_every_call_names_its_repository_and_reads_every_page() -> None:
    fake = FakeGitHub("o/r")
    tracker = GitHubTracker("o/r", fake)
    for key in ("kb:a", "kb:b", "kb:c"):
        tracker.create(item(key))
    assert len(tracker.list(LABEL)) == 3  # two to a page
    assert all(path.startswith("repos/o/r/") for _, path in fake.calls)


def test_a_repository_of_another_name_is_refused() -> None:
    with pytest.raises(TrackerError) as refused:
        GitHubTracker("x/y", FakeGitHub("o/r")).list(LABEL)
    assert refused.value.kind == "failed"


@pytest.mark.parametrize("repo", ["", "r", "a/b/c", "/r", "o/"])
def test_a_repo_that_is_not_owner_slash_name_is_refused(repo: str) -> None:
    with pytest.raises(ValueError, match="owner/name"):
        GitHubTracker(repo, FakeGitHub())


def test_pull_requests_and_unmarked_issues_are_not_tasks() -> None:
    fake = FakeGitHub()
    fake.add_pull("<!-- any-tracker:key=kb:pr -->\n\nx")
    fake.add_issue("a human's issue", labels=(LABEL,))
    tracker = GitHubTracker("o/r", fake)
    assert tracker.list(LABEL) == []
    tracker.create(item("kb:pr"))  # a pull request holding the marker does not hold the key
    assert [h.key for h in tracker.list(LABEL)] == ["kb:pr"]


def test_a_key_held_by_an_issue_without_the_label_is_never_duplicated() -> None:
    fake = FakeGitHub()
    fake.add_issue("<!-- any-tracker:key=kb:a -->\n\nby hand")
    with pytest.raises(TrackerError) as refused:
        GitHubTracker("o/r", fake).create(item())
    assert (refused.value.kind, refused.value.ids) == ("key_held", ("1",))
    assert len(fake.issues) == 1


def test_a_second_holder_that_appears_during_a_create_is_closed_and_reported() -> None:
    fake = FakeGitHub()
    seen = {"scans": 0}

    def racing(args: object, text: str | None) -> str:
        out = fake(args, text)  # type: ignore[arg-type]
        if args[0].startswith("repos/o/r/issues?"):  # type: ignore[index]
            seen["scans"] += 1
            if seen["scans"] == 1:  # the look before the write finds nothing; then a rival writes first
                fake.add_issue("<!-- any-tracker:key=kb:a -->\n\nrival")
        return out

    with pytest.raises(TrackerError) as refused:
        GitHubTracker("o/r", racing).create(item())
    assert refused.value.kind == "key_held"
    assert [i["state"] for i in fake.issues.values()] == ["open", "closed"]


def test_the_syncs_own_comment_does_not_make_a_task_touched_and_a_close_reason_reads_back() -> None:
    fake = FakeGitHub()
    tracker = GitHubTracker("o/r", fake)
    tracker.create(item())
    tracker.comment(tracker.list(LABEL)[0], "Closed by the sync")
    assert not tracker.list(LABEL)[0].touched
    fake.add_comment(1, "a person wrote this")
    assert tracker.list(LABEL)[0].touched
    tracker.close(tracker.list(LABEL)[0], "work done")
    assert tracker.list(LABEL)[0].close_reason == "work done"


def test_a_hand_edited_body_plans_one_rewrite_and_settles() -> None:
    fake = FakeGitHub()
    tracker = GitHubTracker("o/r", fake)
    wanted = [item()]
    apply(tracker, plan(wanted, tracker.list(LABEL)))
    fake.issues[1]["body"] = "<!-- any-tracker:key=kb:a -->\n\nsomeone rewrote this"
    assert [type(s).__name__ for s in plan(wanted, tracker.list(LABEL)).steps] == ["Rewrite"]
    apply(tracker, plan(wanted, tracker.list(LABEL)))
    assert not plan(wanted, tracker.list(LABEL))


@pytest.mark.parametrize("key", ["a --> b", "a\nb"])
def test_a_key_that_would_break_the_marker_is_refused(key: str) -> None:
    fake = FakeGitHub()
    with pytest.raises(TrackerError):
        GitHubTracker("o/r", fake).create(item(key))
    assert not fake.issues


@pytest.mark.slow(budget=200, reason="a real repository: every gh call is a network round trip of about half a second")
@pytest.mark.skipif(
    not os.environ.get("ANY_TRACKER_GITHUB_REPO"), reason="set ANY_TRACKER_GITHUB_REPO to a throwaway owner/name to run the live lane"
)
def test_the_adapter_over_a_real_throwaway_repository_meets_the_contract() -> None:
    repo = os.environ["ANY_TRACKER_GITHUB_REPO"]

    def claim(number: str) -> None:
        login = json.loads(gh_cli(["user"], None))["login"]
        gh_cli([f"repos/{repo}/issues/{number}/assignees", "-X", "POST", "-f", f"assignees[]={login}"], None)

    def note(number: str) -> None:
        gh_cli([f"repos/{repo}/issues/{number}/comments", "-f", "body=a note"], None)

    def release_keys() -> None:  # a closed task still holds its key, and the contract's keys are fixed: free the ones a run left
        rows = json.loads(gh_cli([f"repos/{repo}/issues?state=all&per_page=100", "--paginate"], None).replace("][", ","))
        for row in rows:
            if "any-tracker:key=k:" in (row.get("body") or ""):
                payload = json.dumps({"body": "(released by the live lane)", "state": "closed"})
                gh_cli([f"repos/{repo}/issues/{row['number']}", "-X", "PATCH", "--input", "-"], payload)

    label = f"live-{os.getpid()}"
    release_keys()
    try:
        tracker_contract(lambda: Rig(GitHubTracker(repo), label, claim, note))
    finally:
        release_keys()
