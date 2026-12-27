import pytest

from any_agent import classify, vendors
from any_agent.vendors import anthropic, common, openai, xai


def reason(text, **kw):
    o = classify(1, text, **kw)
    return o.reason if o else None


def test_every_vendor_is_registered_by_name():
    assert sorted(vendors.registry()) == ["anthropic", "common", "openai", "xai"]
    assert [v.name for v in (common.VENDOR, anthropic.VENDOR, openai.VENDOR, xai.VENDOR)] == ["common", "anthropic", "openai", "xai"]


def test_a_vendor_adds_words_to_the_common_ones():
    assert reason("Credit balance is too low") == "credit_exhausted"
    assert reason("Credit balance is too low", only=("anthropic",)) == "credit_exhausted"
    assert reason("Credit balance is too low", only=("openai",)) == "vendor_blip"
    assert reason("personal-team-blocked", only=("xai",)) == "credit_exhausted"
    assert reason("Please run /login", only=("anthropic",)) == "logged_out"
    assert reason("Invalid schema for response_format", only=("openai",)) == "bad_request"


@pytest.mark.parametrize("only", [(), ("openai",)])
@pytest.mark.parametrize(
    ("message", "expected", "exhaustion"),
    [
        ("Your workspace is out of credits. Add credits to continue.", "credit_exhausted", "credit_exhausted"),
        (
            "Your workspace is out of credits. Ask your workspace owner to refill in order to continue.",
            "credit_exhausted",
            "credit_exhausted",
        ),
        ("You hit your spend cap set in your workspace. Increase your spend cap to continue.", "credit_exhausted", "credit_exhausted"),
        (
            "You hit your spend cap set by the owner of your workspace. Ask an owner to increase your spend cap to continue.",
            "credit_exhausted",
            "credit_exhausted",
        ),
        ("You exceeded your current quota, please check your plan and billing details", "credit_exhausted", "credit_exhausted"),
        ('{"error":{"type":"insufficient_quota","code":"insufficient_quota"}}', "credit_exhausted", "credit_exhausted"),
        ("You\u2019ve hit your usage limit. Visit https://chatgpt.com/settings/usage to purchase more credits", "rate_limited", "none"),
        ("You\u2019ve hit your usage limit.", "rate_limited", "none"),
        ("exceeded retry limit, last status: 429 Too Many Requests", "rate_limited", "none"),
        ("quota exceeded for this minute", "rate_limited", "none"),
    ],
)
def test_codex_spend_cap_and_spent_quota_messages_are_credit_exhaustion(
    message: str, expected: str, exhaustion: str, only: tuple[str, ...]
) -> None:
    outcome = classify(1, message, only=only, harness="codex")
    assert outcome is not None
    assert (outcome.reason, outcome.exhaustion) == (expected, exhaustion)
    assert vendors.words(only).spend.search(message) or expected == "rate_limited"


def test_the_common_words_hold_for_any_vendor_choice():
    for only in ((), ("anthropic",), ("openai",), ("xai",)):
        assert reason("429 too many requests", only=only) == "rate_limited"
        assert reason("getaddrinfo ENOTFOUND api", only=only) == "network"
        assert reason("401 unauthorized", only=only) == "logged_out"


@pytest.mark.parametrize("only", [(), ("xai",)])
@pytest.mark.parametrize(
    "message",
    [
        'xAI token refresh failed (400): {"error":"invalid_grant","error_description":"Invalid or unknown refresh token"}',
        "invalid_grant",
        "unknown refresh token",
        "invalid refresh token",
        "token refresh failed",
    ],
)
def test_xai_refresh_token_failures_are_logged_out(message, only):
    assert reason(message, only=only, harness="opencode") == "logged_out"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("getaddrinfo ENOTFOUND api.x.ai", "network"),
        ("refresh token request: ECONNRESET", "network"),
        ("request failed (400)", "vendor_blip"),
        ("invalid_grant_type", "vendor_blip"),
    ],
)
def test_xai_unrelated_errors_are_not_logged_out(message, expected):
    assert reason(message, only=("xai",), harness="opencode") == expected


@pytest.mark.parametrize("only", [("anthropic",), ("openai",)])
def test_xai_refresh_token_words_do_not_apply_to_other_vendors(only):
    assert reason("invalid_grant: invalid refresh token; token refresh failed", only=only, harness="opencode") == "vendor_blip"


def test_the_clis_own_words_hold_for_any_vendor_choice():
    assert reason("No conversation found with session ID x", only=("openai",)) == "bad_request"
    assert reason("no rollout found for thread th-1", only=("anthropic",)) == "bad_request"


def test_the_spend_words_are_the_credit_words_and_more():
    w = vendors.words(("xai",))
    assert w.spend.search("billing cycle cap reached")
    assert w.spend.search("spending limit")
    assert not vendors.words(("anthropic",)).spend.search("cycle cap")


def test_an_unknown_vendor_is_an_error_not_a_silent_miss():
    with pytest.raises(KeyError):
        vendors.words(("nobody",))


CODEX_LIMIT = "You\u2019ve hit your usage limit."
USAGE_PAGE = "https://chatgpt.com/settings/usage"


def classified(message: str, only: tuple[str, ...]) -> tuple[str, str]:
    result = classify(1, message, only=only, harness="codex")
    assert result is not None
    return result.reason, result.exhaustion


@pytest.mark.parametrize("only", [(), ("openai",)])
@pytest.mark.parametrize(
    "message",
    [
        "Your workspace is out of credits. Add credits to continue.",
        "Your workspace is out of credits. Ask your workspace owner to refill in order to continue.",
        "You hit your spend cap set in your workspace. Increase your spend cap to continue.",
        "You hit your spend cap set by the owner of your workspace. Ask an owner to increase your spend cap to continue.",
        "You exceeded your current quota, please check your plan and billing details",
        '{"error":{"code":"insufficient_quota","message":"You exceeded your current quota, please check your plan and billing details."}}',
        "Quota exceeded. Check your plan and billing details.",
    ],
)
def test_openai_spent_credit_and_spend_cap_words_are_credit_exhaustion(message: str, only: tuple[str, ...]) -> None:
    assert classified(message, only) == ("credit_exhausted", "credit_exhausted")


@pytest.mark.parametrize("only", [(), ("openai",)])
@pytest.mark.parametrize(
    "message",
    [
        CODEX_LIMIT + " Try again later.",
        CODEX_LIMIT + " Try again at 3:12 PM.",
        CODEX_LIMIT
        + " Upgrade to Pro (https://chatgpt.com/explore/pro), visit "
        + USAGE_PAGE
        + " to purchase more credits or try again later.",
        CODEX_LIMIT + " Visit " + USAGE_PAGE + " to purchase more credits or try again at 3:12 PM.",
        CODEX_LIMIT.rstrip(".") + " for GPT-5.3-Codex-Spark. Switch to another model now, or try again later.",
        "exceeded retry limit, last status: 429 Too Many Requests",
        "quota",
    ],
)
def test_usage_limit_window_messages_stay_a_limit(message: str, only: tuple[str, ...]) -> None:
    assert classified(message, only) == ("rate_limited", "none")


def test_the_openai_spend_words_belong_to_openai_only() -> None:
    assert reason("You hit your spend cap set in your workspace.", only=("anthropic",)) == "vendor_blip"
