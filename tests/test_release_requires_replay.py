import subprocess
from pathlib import Path

import pytest

from tests.test_release_check import nothing, release  # noqa: F401
from tools.consumer_replay import consumer_replay
from tools.release_blueprint import release_blueprint as rb


def head(repo: Path) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def record(sha: str, *, green: bool, **flags: list[str]) -> consumer_replay.Record:
    consumers: dict[str, consumer_replay.ConsumerResult] = {name: {"steps": [], "flags": found} for name, found in flags.items()}
    return {"sha": sha, "ref": "HEAD", "version": "0.26.1", "tag": "blueprint-v0.26.1", "green": green, "consumers": consumers, "at": ""}


def test_tag_refuses_without_a_record_and_names_the_replay_command(release: Path) -> None:  # noqa: F811
    with pytest.raises(SystemExit, match=r"no replay record.*consumer_replay\.py"):
        rb.tag(release, "0.26.1")
    assert subprocess.run(["git", "tag", "--list"], cwd=release, capture_output=True, text=True, check=True).stdout == ""


def test_tag_refuses_a_red_record_naming_the_flag(release: Path) -> None:  # noqa: F811
    consumer_replay.write_record(release, record(head(release), green=False, ogy=["just check exit 1"]))
    with pytest.raises(SystemExit, match=r"ogy: just check exit 1"):
        rb.tag(release, "0.26.1")


def test_a_record_of_another_commit_does_not_count(release: Path) -> None:  # noqa: F811
    consumer_replay.write_record(release, record("0" * 40, green=True))
    with pytest.raises(SystemExit, match="no replay record"):
        rb.tag(release, "0.26.1")


def test_tag_cuts_the_tag_on_a_green_record_of_this_commit(release: Path) -> None:  # noqa: F811
    consumer_replay.write_record(release, record(head(release), green=True, a2kay=[]))
    rb.tag(release, "0.26.1")
    assert "blueprint-v0.26.1" in subprocess.run(["git", "tag", "--list"], cwd=release, capture_output=True, text=True, check=True).stdout


def test_a_green_trial_of_another_consumer_does_not_authorize_release(tmp_path: Path) -> None:
    consumer_replay.write_record(tmp_path, record("a" * 40, green=True, ogy=[]))
    assert "a2kay" in (consumer_replay.record_problem(tmp_path, "a" * 40) or "")
