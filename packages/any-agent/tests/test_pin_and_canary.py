"""The harness pin: drift is named with both versions, never passed as a minimum; the canary must end clean."""

import stat

import pytest

from any_agent import CanaryError, ClaudeHarness, HarnessDriftError, HarnessPin, LaunchInputs, Summary, canary, check_stream, require_pin
from any_agent.pin import installed_version, parse_version
from any_agent.supervisor import RunOutcome
from any_agent.testing import FakeRun

PIN = HarnessPin(kind="claude", version="2.1.225", model="claude-sonnet-5")


def fake_cli(tmp_path, printed: str) -> str:
    path = tmp_path / "claude"
    path.write_text(f"#!/bin/sh\necho '{printed}'\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


@pytest.mark.parametrize(
    ("text", "version"),
    [("2.1.225 (Claude Code)", "2.1.225"), ("codex-cli 0.12.3", "0.12.3"), ("v1.4.0\n", "1.4.0"), ("no number", None), ("1.2", None)],
)
def test_the_version_is_the_first_dotted_number(text: str, version: str | None) -> None:
    assert parse_version(text) == version


def test_a_pin_needs_an_exact_version() -> None:
    with pytest.raises(ValueError, match="exact dotted version"):
        HarnessPin(kind="claude", version=">=2.1")


def test_the_installed_version_is_asked_of_the_binary(tmp_path) -> None:
    exe = fake_cli(tmp_path, "2.1.225 (Claude Code)")
    assert installed_version(exe, {}) == "2.1.225" and require_pin(PIN, exe, {}) == "2.1.225"
    with pytest.raises(FileNotFoundError):  # a binary that is not there is not silently "no version"
        installed_version(str(tmp_path / "absent"), {})


def test_a_newer_or_silent_binary_is_drift_naming_both(tmp_path) -> None:
    with pytest.raises(HarnessDriftError, match=r"pinned 2\.1\.225, found 2\.1\.251"):
        require_pin(PIN, fake_cli(tmp_path, "2.1.251 (Claude Code)"), {})
    with pytest.raises(HarnessDriftError, match="no version reported"):
        require_pin(PIN, fake_cli(tmp_path, "hello"), {})


def test_a_stream_that_names_another_version_or_model_is_drift() -> None:
    check_stream(PIN, Summary())  # the stream said nothing: the harness could not tell
    check_stream(PIN, Summary(harness_version="2.1.225", model="claude-sonnet-5"))
    with pytest.raises(HarnessDriftError, match=r"found 2\.2\.0"):
        check_stream(PIN, Summary(harness_version="2.2.0"))
    with pytest.raises(HarnessDriftError, match="model drifted: pinned claude-sonnet-5, found claude-opus"):
        check_stream(PIN, Summary(harness_version="2.1.225", model="claude-opus"))


def inputs(exe: str) -> LaunchInputs:
    return LaunchInputs(
        exe=exe,
        cwd="/",
        model="claude-sonnet-5",
        effort="medium",
        prompt="Reply with exactly: OK",
        env={},
        session="12345678-1234-5678-1234-567812345678",
    )


def worker_outcome(summary: Summary, rc: int = 0) -> RunOutcome:
    from any_agent.procs import Worker  # noqa: PLC0415

    return RunOutcome(rc=rc, summary=summary, worker=Worker(pid=1, pgid=1, start="s", boot="b"))


def test_the_canary_passes_a_clean_run_under_the_pin(tmp_path) -> None:
    exe = fake_cli(tmp_path, "2.1.225 (Claude Code)")
    good = worker_outcome(Summary(text="OK", rc=0, harness_version="2.1.225", model="claude-sonnet-5"))
    assert canary(ClaudeHarness(env={}), inputs(exe), PIN, runner=FakeRun(good)) is good


def test_the_canary_fails_loud_on_a_dead_login_an_empty_answer_or_a_drifted_stream(tmp_path) -> None:
    exe = fake_cli(tmp_path, "2.1.225 (Claude Code)")
    run = ClaudeHarness(env={})
    out = worker_outcome(Summary(text="", rc=1, vendor="Invalid API key. Please run /login"), rc=1)
    with pytest.raises(CanaryError, match="logged_out"):
        canary(run, inputs(exe), PIN, runner=FakeRun(out))
    with pytest.raises(CanaryError, match="no answer"):
        canary(run, inputs(exe), PIN, runner=FakeRun(worker_outcome(Summary(text="  ", rc=0))))
    with pytest.raises(HarnessDriftError):
        canary(run, inputs(exe), PIN, runner=FakeRun(worker_outcome(Summary(text="OK", rc=0, harness_version="9.9.9"))))


def test_the_canary_does_not_run_a_drifted_binary(tmp_path) -> None:
    runner = FakeRun(worker_outcome(Summary(text="OK", rc=0)))
    with pytest.raises(HarnessDriftError):
        canary(ClaudeHarness(env={}), inputs(fake_cli(tmp_path, "2.1.251")), PIN, runner=runner)
    assert runner.calls == []
