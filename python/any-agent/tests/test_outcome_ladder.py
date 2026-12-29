import json
from pathlib import Path

import pytest

from any_agent import classify
from any_agent._json import Json
from any_agent.classify import Outcome, UnsupportedModel, limit_words, network_stop, says_login, says_spend, with_network
from any_agent.quota import RateLimit

FIXTURES = sorted((Path(__file__).parent / "fixtures").glob("*.json"))


@pytest.mark.parametrize(
    ("message", "status", "expected"),
    [
        ("", 429, "none"),
        ("rate limit reached", None, "none"),
        ("Not logged in", 401, "none"),
        ("Credit balance is too low", None, "credit_exhausted"),
        ("Credit balance is too low", 429, "credit_exhausted"),
    ],
)
def test_exhaustion_requires_positive_evidence(message, status, expected):
    result = classify(1, message, structured={"http_status": status})
    assert isinstance(result, Outcome)
    assert result.exhaustion == expected


@pytest.mark.parametrize(
    ("message", "status", "reason", "exhaustion"),
    [
        ("You\u2019ve hit your usage limit.", "workspace_owner_credits_depleted", "credit_exhausted", "credit_exhausted"),
        ("You\u2019ve hit your usage limit.", "workspace_member_credits_depleted", "credit_exhausted", "credit_exhausted"),
        ("You\u2019ve hit your usage limit.", "rate_limit_reached", "rate_limited", "window_exhausted"),
        ("You\u2019ve hit your usage limit.", "workspace_owner_usage_limit_reached", "rate_limited", "window_exhausted"),
        ("You\u2019ve hit your usage limit.", "rejected", "rate_limited", "window_exhausted"),
        ("Not logged in", "workspace_owner_credits_depleted", "logged_out", "credit_exhausted"),
    ],
)
def test_a_reported_credit_depletion_is_credit_exhaustion_not_a_spent_window(
    message: str, status: str, reason: str, exhaustion: str
) -> None:
    limit = RateLimit(window=None, exhausted=True, status=status)
    result = classify(1, message, rate_limits=(limit,))
    assert isinstance(result, Outcome)
    assert (result.reason, result.exhaustion) == (reason, exhaustion)


def test_captured_codex_unsupported_model_is_actionable():
    lines = (Path(__file__).parent / "fixtures" / "codex_unsupported_model.jsonl").read_text().splitlines()
    for line in lines:
        event = json.loads(line)
        message = event.get("message") or event["error"]["message"]
        result = classify(1, message, harness="codex")
        assert isinstance(result, UnsupportedModel)
        assert result.reason == "model_unsupported"
        assert result.upgrade == "codex update"
        assert result.detail.startswith("model unsupported: upgrade codex (codex update)")
        assert message in result.detail


@pytest.mark.parametrize("message", ["404: model_not_found", "Unknown model: future-model", "Model future-model not found"])
def test_pi_unsupported_model_advice_respects_the_readiness_pin(message):
    result = classify(1, message, harness="pi")
    assert isinstance(result, UnsupportedModel)
    assert result.upgrade == "pi update"
    assert "pinned by any-agent 1.12.0; a newer pi fails readiness" in result.detail
    assert message in result.detail


@pytest.mark.parametrize("harness", ["codex", "claude", "opencode", "pi"])
def test_model_error_code_and_auth_priority(harness):
    assert isinstance(classify(1, "404: model_not_found", harness=harness), UnsupportedModel)
    login = classify(1, "model_not_found", structured={"http_status": 401}, harness=harness)
    quota = classify(1, "model_not_found", structured={"http_status": 429}, harness=harness)
    assert login is not None
    assert login.reason == "logged_out"
    assert quota is not None
    assert quota.reason == "rate_limited"
    denied = classify(1, "model_not_found: Not logged in", harness=harness)
    assert denied is not None
    assert denied.reason == "logged_out"


def test_codex_metadata_warning_is_not_an_unsupported_model_failure():
    warning = (
        "Model metadata for `gpt-9-nonexistent` not found. Defaulting to fallback metadata; this can degrade performance and cause issues."
    )
    assert not isinstance(classify(1, warning, harness="codex"), UnsupportedModel)
    assert classify(0, stderr="model_not_found", harness="codex") is None


def rows():
    for path in FIXTURES:
        f = json.loads(path.read_text(encoding="utf-8"))
        for row in f["rows"]:
            if "evidence" in row:
                yield pytest.param(row["evidence"], row.get("expected_reason", f.get("expected_reason")), id=f"{path.stem}:{row['id']}")


def distinct_rows() -> list[object]:
    fields = ("rc", "vendor_err", "stderr", "timed_out", "work_seen", "structured")
    kept = {}
    for row in rows():
        ev, want = (json.loads(json.dumps(value)) for value in row.values)
        kept.setdefault(json.dumps([[ev[field] for field in fields], want], sort_keys=True), row)
    return list(kept.values())


@pytest.mark.parametrize(("ev", "want"), distinct_rows())
def test_a_row_of_a_real_run_replays_to_its_reason(ev, want):
    o = classify(ev["rc"], ev["vendor_err"], ev["stderr"], ev["timed_out"], ev["work_seen"], ev["structured"])
    assert (o.reason if o else None) == want


def reason(*a, **kw):
    o = classify(*a, **kw)
    return o.reason if o else None


def test_a_clean_exit_is_done():
    assert classify(0) is None


def test_our_own_facts_come_before_the_vendors_words():
    assert reason(1, "429 rate limit", structured={"secret": "cat ~/.ssh/id"}) == "secrets"
    assert reason(1, structured={"watchdog": "limit", "msg": "credit balance is too low"}) == "credit_exhausted"
    assert reason(-15, structured={"watchdog": "limit", "msg": "usage limit"}) == "rate_limited"
    assert reason(-15, structured={"watchdog": "hung", "net_up": False}) == "network"
    assert reason(-15, structured={"watchdog": "hung"}) == "hung"
    assert reason(-15, timed_out=True) == "timeout"


def test_a_measured_status_comes_before_words():
    assert reason(1, "boom", structured={"http_status": 429}) == "rate_limited"
    assert reason(1, "boom", structured={"http_status": 401}) == "logged_out"
    assert reason(1, "boom", structured={"http_status": 400}) == "bad_request"


def test_the_vendors_words_name_the_reason():
    assert reason(1, "You have hit your usage limit") == "rate_limited"
    assert reason(1, "Credit balance is too low") == "credit_exhausted"
    assert reason(1, "Not logged in") == "logged_out"
    assert reason(1, "invalid_request_error") == "bad_request"
    assert reason(1, "No conversation found with session ID x") == "bad_request"
    assert reason(1, "no rollout found for thread th-1") == "bad_request"
    assert reason(1, 'turn failed {"status": 400}') == "bad_request"
    assert reason(1, 'turn failed {"status": 429}') == "rate_limited"
    assert reason(1, "getaddrinfo ENOTFOUND api") == "network"


def test_a_network_word_after_work_was_done_is_the_workers_failure():
    assert reason(1, "getaddrinfo ENOTFOUND api", work_seen=True) == "worker_failed"


def test_the_exit_code_answers_when_no_words_matched():
    assert reason(-9) == "killed"
    assert reason(1, "something odd") == "vendor_blip"
    assert reason(1, "something odd", work_seen=True) == "worker_failed"
    o = classify(2, "", "stderr tail")
    assert o is not None
    assert o.source == "stderr"
    assert reason(3) == "worker_failed"


def test_stderr_counts_only_on_a_failed_exit():
    assert classify(0, "", "rate limit in a log line") is None


def test_helpers_read_words():
    assert says_login("Please run /login")
    assert not says_login("all fine")
    assert says_spend("spending limit reached")
    assert says_spend("top up your billing")
    assert limit_words("weekly cap", None) == "weekly limit hit"
    assert limit_words("Free usage exceeded", None) == "free usage limit reached"
    assert limit_words("nothing", "5-hour") == "5-hour limit hit"
    assert limit_words("nothing", None) == "usage limit hit"


def test_a_lane_mark_for_credit_or_login_is_its_own_reason_whatever_the_words():
    assert reason(-15, structured={"watchdog": "credit", "msg": "marked out"}) == "credit_exhausted"
    assert reason(-15, structured={"watchdog": "logged_out", "msg": "usage limit"}) == "logged_out"


def test_with_network_turns_only_a_cause_less_failure_into_the_network():
    down, up = (lambda: False), (lambda: True)
    assert with_network(Outcome("hung", "", "ours"), down).reason == "network"
    assert with_network(Outcome("hung", "", "ours"), up).reason == "hung"
    assert with_network(Outcome("worker_failed", "ECONNRESET", "event"), up).reason == "network"
    assert with_network(Outcome("rate_limited", "429", "event"), down).reason == "rate_limited"
    assert network_stop("waiting for network") == Outcome("network", "waiting for network", "event")


@pytest.mark.parametrize(
    ("fact", "want"),
    [
        ("free_model_gone", "rate_limited"),
        ("setup_failed", "setup"),
        ("crashed", "crash"),
        ("signal", "killed"),
    ],
)
def test_a_fact_the_caller_measured_is_a_reason_without_words(fact, want):
    o = classify(None, structured={fact: "the caller's words"})
    assert o == Outcome(want, "the caller's words", "ours")


def test_a_measured_fact_outranks_the_vendors_words():
    assert reason(1, "429 rate limit", structured={"crashed": "boom"}) == "crash"
    assert reason(0, structured={"secret": "cat ~/.ssh/id", "setup_failed": "x"}) == "secrets"


@pytest.mark.parametrize(
    ("structured", "vendor", "timed_out", "reason"),
    [
        ({"refusal": "cyber", "secret": "token"}, "", False, "secrets"),
        ({"refusal": "cyber", "watchdog": "hung", "msg": "silent"}, "", False, "hung"),
        ({"refusal": "cyber"}, "", True, "timeout"),
        ({"refusal": "cyber", "http_status": 401}, "", False, "logged_out"),
        ({"refusal": "cyber"}, "Not logged in", False, "logged_out"),
        ({"refusal": "cyber"}, "rate limit exceeded", False, "rate_limited"),
        ({"refusal": "cyber"}, "Credit balance is too low", False, "credit_exhausted"),
        ({"refusal": "cyber"}, "invalid_request_error: blocked", False, "refused"),
        ({"refusal": "cyber"}, "", False, "refused"),
        ({"refusal": ""}, "", False, None),
    ],
)
def test_refusal_sits_below_our_facts_login_limit_and_credit(
    structured: dict[str, Json], vendor: str, reason: str | None, *, timed_out: bool
) -> None:
    result = classify(0, vendor, "", timed_out, structured=structured)
    assert (result.reason if result else None) == reason
    if reason == "refused":
        assert result == Outcome("refused", "cyber", "harness")
