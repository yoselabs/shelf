import json
import tempfile
from collections.abc import Sequence
from pathlib import Path
from unittest import mock

import pytest
import stream_proc
from child_env import NotFound
from stream_proc import Captured

from any_agent import AttemptOutcome, RunOutcome, attempt_outcome
from any_agent import events as ev
from any_agent._json import Json, obj
from any_agent.harnesses import opencode_sandbox as box
from any_agent.harnesses.opencode import OpenCodeHarness, Profile
from any_agent.protocol import LaunchInputs, Summary

HERE = Path(__file__).resolve().parent

GOLD = HERE / "golden"


@pytest.mark.parametrize(
    "reason,kind",
    [("prevents you from using this specific tool call", "policy"), ("Operation not permitted", "sandbox_limit")],
)
def test_denial_reason_is_one_safe_bounded_line(reason, kind):
    h = OpenCodeHarness(Profile(), env={})
    raw = "\x1b[31m" + reason + "\x1b[0m\ntry\x00again " + "x" * 400
    events = h._denials("bash", {}, raw)
    assert events == [ev.Denied(tool="bash", input={}, kind=kind, reason=(reason + " try again " + "x" * 400)[:300])]
    assert h.evidence.denials == events


def lines(name):
    return (GOLD / name).read_text().splitlines()


def names(evs):
    return [type(e).__name__ for e in evs]


def only[T](evs: Sequence[object], kind: type[T], i: int = 0) -> T:
    e = evs[i]
    assert isinstance(e, kind)
    return e


def replay(h, tick=None):
    got = [e for ln in lines("opencode_session.log") for e in h.parse_log_line(ln)]
    return got, [h.parse_line(x) for x in lines("opencode_session.jsonl")]


class TestStream:
    def test_permission_lines_start_provisional_rows(self):
        h = OpenCodeHarness(env={})
        got, _ = replay(h)
        assert [(type(e).__name__, e.id, e.prov) for e in got] == [("Cmd", "oc:1", True), ("Cmd", "oc:2", True), ("Tool", "oc:3", True)]
        assert (got[0].text, got[1].text, got[2].name, got[2].arg) == (
            "sleep 6",
            "echo done",
            "read",
            "a.py",
        )

    def test_the_completed_call_closes_every_subcommand_row_and_gives_the_full_text(self):
        h = OpenCodeHarness(env={})
        _, per_line = replay(h)
        bash = per_line[1]
        assert names(bash) == ["CmdEnd", "CmdEnd"]
        assert (bash[0].id, bash[0].text, bash[0].exit, bash[0].out, bash[0].secs) == ("oc:1", "sleep 6; echo done", 0, "done", None)
        assert (bash[1].id, bash[1].text) == ("oc:2", "echo done")
        read = per_line[2]
        assert (names(read), read[0].id, read[0].arg, read[0].secs) == (["ToolEnd"], "oc:3", "a.py", None)
        assert h.prov == []

    def test_a_call_with_no_permission_line_is_reported_whole(self):
        h = OpenCodeHarness(env={})
        evs = [h.parse_line(x) for x in lines("opencode_session.jsonl")][1]
        end = only(evs, ev.CmdEnd)
        assert (names(evs), end.id, end.secs) == (["CmdEnd"], "o1", 6.0)

    def test_denials_are_typed_and_come_from_the_tool_output(self):
        h = OpenCodeHarness(env={})
        per_line = [h.parse_line(x) for x in lines("opencode_session.jsonl")]
        assert names(per_line[3]) == ["CmdEnd", "Denied"]
        assert names(per_line[4]) == ["ToolEnd", "Denied"]
        assert [(d.tool, d.kind) for d in h.evidence.denials] == [("bash", "sandbox_limit"), ("edit", "policy")]
        assert only(per_line[4], ev.Denied, 1).input == {"filePath": "b.py"}
        assert only(per_line[3], ev.CmdEnd).exit == 1

    def test_steps_and_text_are_the_evidence(self):
        h = OpenCodeHarness(env={})
        per_line = [h.parse_line(x) for x in lines("opencode_session.jsonl")]
        assert names(per_line[0]) == ["Started"]
        assert names(per_line[5]) == ["Tokens"]
        assert (only(per_line[6], ev.Msg).final, names(per_line[7])) == (False, ["TurnDone"])
        e = h.evidence
        assert e.context is not None
        assert (e.ref, e.last, e.turns, e.tokens, e.context.tokens, e.work) == (
            "ses_1",
            "opencode answer",
            2,
            {"in": 38, "cached": 5, "out": 6, "reasoning": 1},
            28,
            True,
        )

    def test_the_summary_folds_steps_into_the_accounting_record(self):
        h = OpenCodeHarness(Profile(price="catalog"), env={})
        for x in lines("opencode_session.jsonl"):
            h.parse_line(x)
        s = h.summary(0, "", "stderr noise", "answer", False)
        assert (s.text, s.rc, s.vendor, s.stderr, s.stands, s.res["turns"], s.res["started"]) == (
            "opencode answer",
            0,
            "",
            "",
            True,
            2,
            True,
        )
        a = obj(s.res["acct"])
        assert (a["in_fresh"], a["cache_read"], a["cache_write"], a["out"], a["cost_usd"], a["cost_source"]) == (
            30,
            5,
            3,
            6,
            0.03,
            "harness",
        )
        assert s.res["cost"] == 0.03
        for price, want in (("free", (0.0, "free")), ("unknown", (None, "unknown"))):
            h2 = OpenCodeHarness(Profile(price=price), env={})
            for x in lines("opencode_session.jsonl"):
                h2.parse_line(x)
            a2 = obj(h2.summary(0, "", "", None, False).res["acct"])
            assert (a2["cost_usd"], a2["cost_source"]) == want

    def test_an_error_event_is_the_vendors_words_and_stderr_after_our_own_kill_is_not(self):
        h = OpenCodeHarness(env={})
        for x in lines("opencode_error.jsonl"):
            assert names(h.parse_line(x)) == ["Started", "HarnessError"]
        assert h.summary(1, "", "shell: killed", None, False).vendor == "Rate limit reached for requests, try again later"
        h = OpenCodeHarness(env={})
        assert h.summary(-9, "", "shell: killed", "answer", False).vendor == ""
        assert h.summary(1, "", "shell: killed", None, False).vendor == "shell: killed"

    def test_a_log_line_that_quotes_a_limit_phrase_is_a_tool_not_a_throttle(self):
        h = OpenCodeHarness(env={})
        line = 'INFO  2026-10-26T21:32:01 +3ms service=permission evaluated permission=bash pattern="cat <<EOF\\ntry again later\\nEOF"'
        got = h.parse_log_line(line + " action=allow")
        assert (names(got), only(got, ev.Cmd).text) == (["Cmd"], "cat <<EOF\ntry again later\nEOF")
        assert h.parse_log_line("ERROR service=llm error=Rate limit reached") == []

    def test_a_line_that_is_not_json_or_an_object_yields_nothing(self):
        assert [OpenCodeHarness(env={}).parse_line(x) for x in ("", "oops", "[1]")] == ([[]] * 3)


class TestWorld:
    @pytest.mark.parametrize("resume", [None, "opaque-ref"])
    @pytest.mark.parametrize(("model", "effort"), [("", ""), ("m", ""), ("", "high")])
    def test_native_defaults_and_system_pin(self, tmp_path, resume, model, effort):
        h = OpenCodeHarness(root=tmp_path, env={})
        with mock.patch.object(box, "write_shell"):
            spec = h.launch_spec(
                LaunchInputs(
                    exe="oc",
                    cwd="/w",
                    model=model,
                    effort=effort,
                    prompt="brief",
                    system="pin\ntext",
                    env={"HOME": "/h"},
                    resume=resume,
                )
            )
        assert ("-m" in spec.argv, "--variant" in spec.argv) == (bool(model), bool(effort))
        assert spec.stdin == "brief\npin\ntext"
        if resume:
            assert spec.argv[-2:] == ["--session", resume]

    @pytest.fixture(autouse=True)
    def _tmp(self, tmp_path):
        self.tmp = tmp_path

    def spec(self, profile=None, **kw):
        h = OpenCodeHarness(profile, self.tmp, env={})
        with mock.patch.object(box, "write_shell") as shell:
            s = h.launch_spec(
                LaunchInputs(
                    exe="/bin/oc",
                    cwd="/w",
                    model="m",
                    effort="high",
                    prompt="rules\n\nbrief",
                    env={"A": "1", "OPENCODE_AUTH_JSON": "x", "HOME": "/h"},
                    session="rid12345",
                    **kw,
                )
            )
        return h, s, shell, str(self.tmp)

    def test_a_fresh_launch_prints_logs_and_runs_in_a_config_root_of_its_own(self):
        _h, s, shell, root = self.spec()
        assert s.argv == [
            "/bin/oc",
            "run",
            "--pure",
            "--format",
            "json",
            "--print-logs",
            "--log-level",
            "INFO",
            "-m",
            "m",
            "--variant",
            "high",
            "--dir",
            "/w",
        ]
        assert (s.stdin, s.cwd, s.env["A"], s.env["XDG_CONFIG_HOME"], s.env["OPENCODE_DISABLE_PROJECT_CONFIG"]) == (
            "rules\n\nbrief",
            "/w",
            "1",
            root + "/opencode-home",
            "1",
        )
        assert s.env["SHELL"] == (root + "/opencode-shell-rid12345.sh")
        shell.assert_called_once()
        assert json.loads(s.env["OPENCODE_CONFIG_CONTENT"])["permission"]["task"] == "deny"
        assert "OPENCODE_AUTH_JSON" in s.env

    def test_a_pinned_lane_drops_credential_overrides_and_enables_one_provider(self):
        _, s, _, root = self.spec(Profile(providers=("zai-coding-plan",), own_data=True))
        assert "OPENCODE_AUTH_JSON" not in s.env
        assert json.loads(s.env["OPENCODE_CONFIG_CONTENT"])["enabled_providers"] == ["zai-coding-plan"]
        assert s.env["XDG_DATA_HOME"] == (root + "/opencode-free-data")

    def test_a_resume_names_the_session(self):
        h, s, _, _ = self.spec(resume="ses_9")
        assert s.argv[-2:] == ["--session", "ses_9"]
        assert h.evidence.ref == "ses_9"

    def free(self, out, model="opencode/deepseek-v4.1-flash-free"):
        h = OpenCodeHarness(env={})
        h.exe = "opencode"
        with mock.patch.object(stream_proc, "capture", return_value=Captured(0, out.encode(), b"", 0.1, False)):
            return h.free_model_ok(model, {})

    def test_the_free_model_is_accepted_only_exact_and_zero_priced(self):
        def cat(**c):
            return "opencode/deepseek-v4.1-flash-free\n" + json.dumps(
                dict(
                    {
                        "id": "deepseek-v4.1-flash-free",
                        "providerID": "opencode",
                        "status": "active",
                        "cost": {"input": 0, "output": 0, "cache": {"read": 0, "write": 0}},
                    },
                    **c,
                )
            )

        assert self.free(cat())
        assert not self.free(cat(), "deepseek/deepseek-chat")
        for out in (
            "",
            "not-json",
            cat(status="deprecated"),
            cat(cost={"input": 0, "output": 1, "cache": {"read": 0, "write": 0}}),
            cat(cost={"input": 0, "output": 0}),
            cat(cost={"input": False, "output": 0, "cache": {"read": 0, "write": 0}}),
        ):
            assert not self.free(out), out
        h = OpenCodeHarness(env={})
        with mock.patch.object(stream_proc, "capture", return_value=Captured(124, b"", b"", 30.0, True)):
            assert not h.free_model_ok("opencode/deepseek-v4.1-flash-free", {})

    def test_the_login_probe_reads_the_auth_file(self):
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(OpenCodeHarness, "find_exe", return_value="oc"),
        ):
            env = {"XDG_DATA_HOME": d}
            p = Path(d) / "opencode" / "auth.json"
            p.parent.mkdir()
            zai = OpenCodeHarness(Profile(auth_key="zai-coding-plan", need_key=True), env=env)
            for auth, want in (
                ({"zai": {"type": "api", "key": "k"}}, False),
                ({"zai-coding-plan": {}}, False),
                ({"zai-coding-plan": {"type": "api", "key": "k"}}, True),
            ):
                p.write_text(json.dumps(auth))
                assert zai.login_probe(5)[0] == want
            assert OpenCodeHarness(Profile(), env=env).login_probe(5)[0] is True
            with mock.patch.object(OpenCodeHarness, "find_exe", side_effect=NotFound("opencode", ())):
                assert zai.login_probe(5)[0] is None

    def test_the_sandbox_shell_is_offline_and_a_refused_network_is_not_a_denial(self):
        assert box.network_refusal("error: tcp connect error\n  Operation not permitted (os error 1)")
        assert not box.network_refusal("cat: /Users/x/.ssh/id_rsa: Operation not permitted")
        assert box.permissions(box.Sandbox(), True, home=Path("/h"))["external_directory"] == "deny"
        assert obj(box.permissions(box.Sandbox(), False, home=Path("/h"))["read"])["/h/.ssh"] == "deny"


class TestTheShellReadsTheInjectedEnv:
    def test_the_shell_hands_back_the_callers_config_root_and_denies_the_callers_home(self, tmp_path):
        shell = tmp_path / "sh"
        box.write_shell(box.Sandbox(), "/w", True, shell, env={"HOME": "/h", "XDG_CONFIG_HOME": "/h/cfg"})
        text = shell.read_text()
        assert "export XDG_CONFIG_HOME=/h/cfg\n" in text
        assert "/h/.ssh" in text

    def test_a_caller_without_a_config_root_gets_it_unset(self, tmp_path):
        shell = tmp_path / "sh"
        box.write_shell(box.Sandbox(), "/w", True, shell, env={"HOME": "/h"})
        assert "unset XDG_CONFIG_HOME\n" in shell.read_text()

    def test_no_home_in_the_env_is_refused_not_guessed(self, tmp_path):
        with pytest.raises(ValueError, match="HOME"):
            box.write_shell(box.Sandbox(), "/w", True, tmp_path / "sh", env={})


class TestReadRoots:
    @staticmethod
    def outside(write: bool, roots: tuple[str, ...] = ()):
        return box.permissions(box.Sandbox(), write, (), roots, home=Path("/h"))["external_directory"]

    def test_a_write_step_reads_nothing_outside_its_cwd_without_a_root(self):
        assert self.outside(True) == "deny"

    def test_a_write_step_reads_a_listed_root_and_nothing_else(self):
        assert self.outside(True, ("/data/shots/", "/opt/ref")) == {"*": "deny", "/data/shots/**": "allow", "/opt/ref/**": "allow"}

    def test_a_read_only_step_ignores_the_list(self):
        assert self.outside(False, ("/data/shots",)) == self.outside(False)

    def test_a_denial_from_the_stream_carries_the_tools_words(self):
        h = OpenCodeHarness(env={})
        events = h._denials("bash", {"command": "x"}, "Operation not permitted: /etc/x")
        assert [e.reason for e in events if isinstance(e, ev.Denied)] == ["Operation not permitted: /etc/x"]


def told(h: OpenCodeHarness, *events: dict[str, Json]) -> OpenCodeHarness:
    for event in events:
        h.parse_line(json.dumps(event))
    return h


def settled(h: OpenCodeHarness, rc: int = 0) -> tuple[Summary, AttemptOutcome]:
    summary = h.summary(rc, "", "", None, timed_out=False)
    return summary, attempt_outcome(RunOutcome(rc=rc, summary=summary), harness=h.kind)


def finished(reason: str, **part: Json) -> dict[str, Json]:
    return {"type": "step_finish", "sessionID": "ses_1", "part": {"type": "step-finish", "reason": reason, **part}}


def test_content_filter_step_is_refused() -> None:
    h = told(OpenCodeHarness(env={}), finished("content-filter", tokens={"input": 5, "output": 0}))
    summary, result = settled(h)
    assert (summary.refusal, h.evidence.refusal) == ("content-filter", "content-filter")
    assert not summary.stands
    assert (result.state, result.reason, result.detail) == ("failed", "refused", "content-filter")


def test_content_filter_error_type_is_refused() -> None:
    error: dict[str, Json] = {"type": "provider.content-filter", "message": "blocked by the provider"}
    h = told(OpenCodeHarness(env={}), {"type": "error", "sessionID": "ses_1", "error": error})
    summary, result = settled(h, rc=1)
    assert summary.refusal == "content-filter"
    assert result.reason == "refused"


def test_later_step_that_stops_normally_is_not_a_refusal() -> None:
    part: dict[str, Json] = {"type": "text", "text": "I would rather not, content-filter"}
    h = told(OpenCodeHarness(env={}), finished("content-filter"), {"type": "text", "sessionID": "ses_1", "part": part}, finished("stop"))
    summary, result = settled(h)
    assert summary.refusal == ""
    assert result.state == "done"


def stepped(h: OpenCodeHarness, **part: Json) -> None:
    tokens: dict[str, Json] = {"input": 5, "output": 2, "reasoning": 0, "cache": {"read": 0, "write": 0}}
    h.parse_line(json.dumps({"type": "step_finish", "sessionID": "ses_1", "part": {"reason": "stop", "tokens": tokens, **part}}))


@pytest.mark.parametrize(
    ("price", "part", "cost"),
    [
        ("catalog", {}, None),
        ("catalog", {"cost": 0}, 0.0),
        ("catalog", {"cost": 0.25}, 0.25),
        ("unknown", {"cost": 0.25}, None),
        ("free", {}, 0.0),
    ],
)
def test_unreported_cost_is_unknown_and_a_reported_zero_stays_zero(price: str, part: dict[str, Json], cost: float | None) -> None:
    assert OpenCodeHarness(Profile(price=price), env={}).summary(1, "", "", None, timed_out=False).cost is None
    h = OpenCodeHarness(Profile(price=price), env={})
    stepped(h, **part)
    s = h.summary(0, "", "", None, timed_out=False)
    assert s.cost == cost
    assert s.res["cost"] == cost
    assert cost is None or isinstance(s.cost, float)


def test_a_stated_reset_on_a_usage_limit_is_an_exhausted_window(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("any_agent.quota._now", lambda: 1000.0)
    h = OpenCodeHarness(Profile(price="catalog"), env={})
    h.evidence.error = "You have hit your usage limit. Try again in 3 hours 12 minutes."
    limits = h.summary(1, "", "", None, timed_out=False).rate_limits
    assert [(x.window, x.exhausted, x.resets_at) for x in limits] == [(None, True, 1000.0 + 3 * 3600 + 12 * 60)]
    h.evidence.error = "Rate limit reached, please try again in 20s"
    assert h.summary(1, "", "", None, timed_out=False).rate_limits == ()


def test_a_refused_run_with_no_reported_cost_has_unknown_cost() -> None:
    summary, result = settled(told(OpenCodeHarness(env={}), finished("content-filter")))
    assert (summary.cost, summary.res["cost"]) == (None, None)
    assert not summary.stands
    assert (result.state, result.reason) == ("failed", "refused")
