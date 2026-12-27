from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from any_route import DEFAULT, License, Model, Pick, Routes, Wait, closed, pace, pick, pick_model, routes_from, spare, up

NOW = 1_800_000_000.0
HOUR, DAY, WEEK = 3600, 86400, 7 * 86400
CLAUDE, CODEX = License("claude-plan", "claude"), License("codex-plan", "codex")
BOTH = Routes(licenses=(CLAUDE, CODEX))


def _got(result: Pick | Wait) -> tuple[str, str, str, str]:
    assert isinstance(result, Pick)
    return result.license.name, result.model.alias, result.effort, result.tier


def test_the_tier_order_decides_and_each_model_runs_on_its_own_providers_license() -> None:
    assert _got(pick(BOTH, "high", {}, NOW)) == ("codex-plan", "sol", "high", "high")
    assert _got(pick(Routes(licenses=(CLAUDE,)), "high", {}, NOW)) == ("claude-plan", "opus", "high", "high")
    assert _got(pick(BOTH, "low", {}, NOW)) == ("codex-plan", "luna", "low", "low")
    assert _got(pick(BOTH, "mid", {}, NOW)) == ("codex-plan", "sol", "medium", "mid")


def test_a_closed_license_hands_over_inside_the_tier_and_never_below_it() -> None:
    result = pick(BOTH, "mid", {"codex-plan": NOW + 3 * HOUR}, NOW)
    assert _got(result) == ("claude-plan", "sonnet", "medium", "mid")
    assert isinstance(result, Pick)
    assert "codex-plan/sol is closed" in result.why
    both_shut = pick(BOTH, "mid", {"codex-plan": NOW + 3 * DAY, "claude-plan": NOW + 2 * DAY}, NOW)
    assert both_shut == Wait(NOW + 2 * DAY, "every choice for tier mid is closed")


def test_a_models_own_weekly_cap_leaves_its_neighbours_open() -> None:
    only = Routes(licenses=(CLAUDE,))
    assert _got(pick(only, "high", {"claude-plan/opus": NOW + 3 * DAY}, NOW)) == ("claude-plan", "fable", "high", "high")


def test_a_first_choice_that_reopens_soon_is_waited_for() -> None:
    result = pick(BOTH, "mid", {"codex-plan": NOW + 300}, NOW)
    assert isinstance(result, Wait)
    assert result.until == NOW + 300
    assert _got(pick(BOTH, "mid", {"codex-plan": NOW - 1}, NOW))[0] == "codex-plan"


def test_stepping_down_is_opt_in_and_only_past_the_longest_wait() -> None:
    down = Routes(licenses=(CLAUDE,), step_down=True)
    shut = {"claude-plan/opus": NOW + 3 * DAY, "claude-plan/fable": NOW + 3 * DAY}
    result = pick(down, "high", shut, NOW)
    assert _got(result) == ("claude-plan", "sonnet", "medium", "mid")
    assert isinstance(result, Pick)
    assert "the wait was too long" in result.why
    assert isinstance(pick(down, "high", dict.fromkeys(shut, NOW + HOUR), NOW), Wait)
    assert isinstance(pick(Routes(licenses=(CLAUDE,)), "high", shut, NOW), Wait)


def test_spare_weekly_quota_runs_mid_work_on_that_licenses_high_models() -> None:
    assert _got(pick(BOTH, "mid", {}, NOW, spare_on={"claude-plan"})) == ("claude-plan", "opus", "high", "high")
    assert _got(pick(BOTH, "low", {}, NOW, spare_on={"claude-plan"})) == ("codex-plan", "luna", "low", "low")
    assert spare(40.0, 10080, NOW + 0.2 * WEEK, NOW)
    assert not spare(70.0, 10080, NOW + 0.2 * WEEK, NOW)
    assert not spare(10.0, 10080, NOW + 0.6 * WEEK, NOW)
    assert not spare(10.0, 300, NOW + 600, NOW)
    assert not spare(10.0, 10080, None, NOW)


def test_where_keeps_what_is_ready_and_a_licenses_own_list_filters_the_offers() -> None:
    assert _got(pick(BOTH.where(lambda lic, _model: lic.provider != "codex"), "mid", {}, NOW))[1] == "sonnet"
    assert _got(pick(BOTH.where(lambda _lic, model: model.alias != "sol"), "high", {}, NOW)) == ("claude-plan", "opus", "high", "high")
    assert BOTH.where(lambda _lic, _model: True) == BOTH

    def untrained(routes: Routes) -> Routes:
        return routes.where(lambda _lic, model: routes.catalog.trains(model.provider) == "no")

    free = Routes(licenses=(License("free", "deepseek"), License("local", "pi")), catalog=DEFAULT.override(tiers={"low": ["deepseek"]}))
    assert _got(pick(free, "low", {}, NOW))[1] == "deepseek"
    assert [lic.name for lic in untrained(free).licenses] == ["local"]
    with pytest.raises(ValueError, match="no license offers"):
        pick(untrained(free), "low", {}, NOW)
    narrow = Routes(licenses=(License("claude-plan", "claude", only=("fable",)),))
    assert _got(pick(narrow, "high", {}, NOW))[1] == "fable"
    for alias in ("sol", "gpt-0"):
        with pytest.raises(ValueError, match="not a claude model"):
            Routes(licenses=(License("x", "claude", only=(alias,)),))
    with pytest.raises(ValueError, match="unknown tier"):
        pick(BOTH, "huge", {}, NOW)


KEY = License("claude-key", "claude", kind="api_key", key_env="WORK_KEY")
NAMED = Routes(licenses=(CLAUDE, CODEX, KEY, License("box", "pi")), step_down=True)


@pytest.mark.parametrize(
    ("selector", "shut", "expected"),
    [
        ("opus", {}, ("claude-plan", "opus", "high", "high")),
        (" Opus ", {}, ("claude-plan", "opus", "high", "high")),
        ("claude-sonnet-5-6", {}, ("claude-plan", "sonnet", "medium", "mid")),
        ("codex:gpt-6-luna", {}, ("codex-plan", "luna", "low", "low")),
        ("sol", {}, ("codex-plan", "sol", "high", "high")),
        ("claude:claude-next", {}, ("claude-plan", "claude-next", "", "")),
        ("pi", {}, ("box", "pi", "", "")),
        ("pi:box/some-model", {}, ("box", "box/some-model", "", "")),
        ("opus", {"claude-plan": NOW + DAY}, ("claude-key", "opus", "high", "high")),
        ("opus", {"claude-plan/opus": NOW + DAY}, ("claude-key", "opus", "high", "high")),
        ("opus", {"claude-plan/fable": NOW + DAY, "codex-plan": NOW + DAY}, ("claude-plan", "opus", "high", "high")),
        ("opus", {"claude-plan": NOW - 1}, ("claude-plan", "opus", "high", "high")),
        ("opus", {"claude-key": NOW + 300}, ("claude-plan", "opus", "high", "high")),
    ],
)
def test_a_named_model_runs_on_the_first_open_license_of_its_provider(
    selector: str, shut: dict[str, float], expected: tuple[str, str, str, str]
) -> None:
    result = pick_model(NAMED, selector, shut, NOW)
    assert _got(result) == expected
    assert isinstance(result, Pick)
    assert result.why == ("the model was named" if result.license.name != "claude-key" else "the model was named; claude-plan is closed")


@pytest.mark.parametrize(
    ("shut", "until"),
    [
        ({"claude-plan": NOW + 3 * DAY, "claude-key": NOW + 2 * DAY}, NOW + 2 * DAY),
        ({"claude-plan/opus": NOW + DAY, "claude-key": NOW + 2 * DAY}, NOW + DAY),
        ({"claude-plan": NOW + 300}, NOW + 300),
        ({"claude-plan": NOW + 900, "claude-key": NOW + 2 * DAY}, NOW + 900),
    ],
)
def test_a_named_model_waits_and_never_runs_as_another_model_or_a_lower_tier(shut: dict[str, float], until: float) -> None:
    result = pick_model(NAMED, "opus", shut, NOW)
    assert isinstance(result, Wait)
    assert result.until == until
    assert ("reopens soon" in result.why) == (until - NOW <= NAMED.wait_under_s)
    assert _got(pick(NAMED, "high", shut, NOW))[1] != "opus"


@pytest.mark.parametrize(
    ("routes", "selector", "problem"),
    [
        (Routes(licenses=(CODEX,)), "opus", "no license can run model 'opus'"),
        (Routes(licenses=(License("claude-plan", "claude", only=("fable",)),)), "opus", "no license can run model 'opus'"),
        (Routes(licenses=(License("claude-plan", "claude", only=("fable",)),)), "claude:claude-next", "no license can run model"),
        (BOTH.where(lambda _lic, model: model.alias != "opus"), "opus", "no license can run model 'opus'"),
        (BOTH.where(lambda lic, _model: lic.provider != "claude"), "sonnet", "no license can run model 'sonnet'"),
        (BOTH, "pi", "no license can run model 'pi'"),
        (BOTH, "gpt-0", "unknown model"),
        (BOTH, "local:tiny", "unknown model"),
    ],
)
def test_a_named_model_no_license_can_run_is_refused(routes: Routes, selector: str, problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        pick_model(routes, selector, {}, NOW)


def test_only_typed_evidence_closes_and_only_a_finished_launch_reopens() -> None:
    def row(**kw: object) -> dict[str, object]:
        return {"license": "claude-plan", "model": "opus", "state": "failed", "exhaustion": "none", "at": NOW - 100, "seconds": 40.0} | kw

    window = row(exhaustion="window_exhausted", window="five_hour", resets_at=NOW + 900)
    assert closed([window], NOW) == {"claude-plan": NOW + 900}
    assert closed([window], NOW + 901) == {}
    assert closed([window, row(reason="hung")], NOW) == {"claude-plan": NOW + 900}
    assert closed([window, row(state="done")], NOW) == {}
    assert closed([row(reason="rate_limited")], NOW) == {}
    weekly = row(exhaustion="window_exhausted", window="seven_day_opus", resets_at=NOW + DAY)
    assert closed([weekly], NOW) == {"claude-plan/opus": NOW + DAY}
    assert closed([row(exhaustion="window_exhausted")], NOW, 1800) == {"claude-plan/opus": NOW - 60 + 1800}
    for cause in ("credit_exhausted", "usage_credits", "spent_usd"):
        assert closed([row(exhaustion=cause)], NOW, 1800) == {"claude-plan": NOW - 60 + 1800}
    assert closed([row(exhaustion="usage_credits", window="five_hour", resets_at=True)], NOW, 600) == {"claude-plan": NOW - 60 + 600}


ENDED = NOW - 60


@pytest.mark.parametrize(
    ("evidence", "later", "expected"),
    [
        ({"resets_at": ENDED + 30 * DAY}, 0, {"claude-plan": ENDED + 8 * DAY}),
        ({"resets_at": ENDED + 8 * DAY}, 0, {"claude-plan": ENDED + 8 * DAY}),
        ({"resets_at": ENDED + 30 * DAY}, 7 * DAY, {"claude-plan": ENDED + 8 * DAY}),
        ({"resets_at": ENDED + 30 * DAY}, 8 * DAY, {}),
        ({"resets_at": ENDED}, 0, {"claude-plan": ENDED + 1800}),
        ({"resets_at": ENDED - WEEK}, 0, {"claude-plan": ENDED + 1800}),
        ({"resets_at": ENDED - WEEK}, 1700, {"claude-plan": ENDED + 1800}),
        ({"resets_at": ENDED - WEEK}, 1800, {}),
        ({"resets_at": ENDED + 100}, 0, {"claude-plan": ENDED + 100}),
        ({"resets_at": ENDED + 100}, 100, {}),
        ({"resets_at": ENDED + 100}, HOUR, {}),
        ({"resets_at": NOW + 30 * DAY, "at": None}, 0, {"claude-plan": NOW + 40 + 8 * DAY}),
        ({"resets_at": NOW + 40, "at": None}, 0, {"claude-plan": NOW + 40 + 1800}),
        ({"resets_at": NOW + 60 * DAY, "at": NOW + 30 * DAY}, 0, {"claude-plan": NOW + 40 + 8 * DAY}),
        ({"at": NOW + 30 * DAY}, 0, {"claude-plan": NOW + 40 + 1800}),
        ({"seconds": -5 * DAY}, 0, {"claude-plan": NOW - 100 + 1800}),
    ],
)
def test_a_reset_is_held_between_the_rows_end_and_eight_days_after_it(
    evidence: dict[str, object], later: int, expected: dict[str, float]
) -> None:
    row = {"license": "claude-plan", "model": "opus", "exhaustion": "credit_exhausted", "at": NOW - 100, "seconds": 40.0} | evidence
    assert closed([row], NOW + later, 1800) == expected


def test_pace_projects_a_window_to_its_reset() -> None:
    reset = NOW + 2.5 * HOUR
    assert pace(30.0, 300, reset, NOW - 10, NOW) == "healthy"
    assert pace(45.0, 300, reset, NOW - 10, NOW) == "watch"
    assert pace(60.0, 300, reset, NOW - 10, NOW) == "will-run-out"
    assert pace(100.0, 300, reset, NOW - 10, NOW) == "exhausted now"
    assert pace(1.0, 300, NOW + 5 * HOUR - 60, NOW - 10, NOW) == "gathering pace"
    assert pace(30.0, 300, reset, NOW - 400, NOW) == "stale"
    assert pace(30.0, 300, None, NOW, NOW) == "unknown"
    assert pace(130.0, 300, reset, NOW, NOW) == "unknown"


def test_routes_come_from_a_strict_mapping() -> None:
    routes = routes_from(
        {
            "wait_under_s": 60,
            "step_down": True,
            "tiers": {"high": ["opus", "fable"]},
            "training": {"zai": "no"},
            "license": [
                {
                    "name": "claude-plan",
                    "provider": "claude",
                    "credits": True,
                    "parallel": 2,
                    "login_dir": "/srv/logins/work",
                    "exe": "claude",
                },
                {"name": "key", "provider": "claude", "kind": "api_key", "key_env": "WORK_KEY", "budget_usd": 25, "period_days": 30},
            ],
        }
    )
    assert (routes.licenses[0].login_dir, routes.licenses[0].exe, routes.roles) == ("/srv/logins/work", "claude", {})
    first, key = routes.licenses
    assert (first.credits, first.parallel, key.budget_usd, key.period_days) == (True, 2, Decimal(25), 30)
    assert (routes.wait_under_s, routes.max_wait_s, routes.step_down) == (60, 6 * HOUR, True)
    assert _got(pick(routes, "high", {}, NOW)) == ("claude-plan", "opus", "high", "high")
    assert not License("x", "claude").credits
    assert (up("low"), up("mid"), up("high")) == ("mid", "high", "high")


def test_local_configuration_adds_models_and_a_tier_may_name_them() -> None:
    routes = routes_from(
        {
            "models": [
                {"alias": "local", "provider": "pi", "id": "box/some-model", "note": "mine"},
                {"alias": "pi", "provider": "pi", "id": "", "explicit": True, "premium": True},
            ],
            "tiers": {"low": ["local", "haiku"]},
            "license": [{"name": "box", "provider": "pi", "only": ["local"]}, {"name": "claude-plan", "provider": "claude"}],
        }
    )
    assert _got(pick(routes, "low", {}, NOW)) == ("box", "local", "low", "low")
    assert routes.catalog.model("local") == Model("local", "pi", "box/some-model", note="mine")
    assert routes.catalog.model("pi") == Model("pi", "pi", "", explicit=True, premium=True)
    assert _got(pick(routes, "low", {"box": NOW + DAY}, NOW))[1] == "haiku"


DELEGATE = {"scout": "low", "build": "mid", "think": "high"}
FACTORY = {"shape": "high", "plan": "high", "review": "high", "implement": "mid", "reflect": "low", "summarize": "low"}


@pytest.mark.parametrize(
    ("roles", "role", "default", "tier"),
    [
        (DELEGATE, "scout", "mid", "low"),
        (DELEGATE, "think", "mid", "high"),
        (FACTORY, "review", "mid", "high"),
        (FACTORY, "implement", "low", "mid"),
        (FACTORY, "summarize", "mid", "low"),
        (FACTORY, "scout", "mid", "mid"),
        (FACTORY, "scout", "high", "high"),
        ({}, "anything", "mid", "mid"),
    ],
)
def test_a_role_names_its_tier_and_an_unknown_role_takes_the_default(roles: dict[str, str], role: str, default: str, tier: str) -> None:
    routes = routes_from({"license": [{"name": "claude-plan", "provider": "claude"}], "roles": roles})
    assert routes.tier_for(role, default) == tier
    assert Routes(licenses=(CLAUDE,), roles=roles).tier_for(role, default) == tier
    assert BOTH.tier_for(role) == "mid"


def test_a_role_or_a_default_that_names_no_tier_is_refused() -> None:
    with pytest.raises(ValueError, match="a role names a tier"):
        Routes(licenses=(CLAUDE,), roles={"build": "medium"})
    with pytest.raises(ValueError, match="a role names a tier"):
        Routes(licenses=(CLAUDE,), roles={"": "mid"})
    with pytest.raises(ValueError, match="unknown tier"):
        BOTH.tier_for("build", "medium")


@pytest.mark.parametrize(
    ("kind", "key_env", "login_dir", "exe"),
    [
        ("subscription", "", "", "/opt/tools/claude"),
        ("subscription", "", "", "bin\\claude"),
        ("subscription", "", "", "../claude"),
        ("subscription", "", "", ".."),
        ("subscription", "", "", "."),
        ("subscription", "", "", "-rf"),
        ("subscription", "", "", "--version"),
        ("subscription", "", "", "cla\x00ude"),
        ("subscription", "", "", " "),
        ("subscription", "", "", "claude --yolo"),
        ("subscription", "", "", "claude\n"),
        ("api_key", "sk-ant-not-a-name", "", ""),
        ("api_key", "lower_case", "", ""),
        ("api_key", "1KEY", "", ""),
        ("api_key", "MY KEY", "", ""),
        ("api_key", "KEY=value", "", ""),
        ("api_key", "KEY\n", "", ""),
        ("subscription", "$HOME", "", ""),
        ("subscription", "", "relative/logins", ""),
        ("subscription", "", "~/logins", ""),
        ("subscription", "", "/home/~someone", ""),
        ("subscription", "", "/srv/logins/../other", ""),
        ("subscription", "", "/srv/logins/..", ""),
        ("subscription", "", "/srv\\..\\other", ""),
        ("subscription", "", "/srv/log\x00ins", ""),
        ("api_key", "WORK_KEY", "/srv/logins", ""),
    ],
)
def test_a_license_refuses_a_path_for_a_program_a_value_for_a_key_name_and_a_loose_login_folder(
    kind: str, key_env: str, login_dir: str, exe: str
) -> None:
    with pytest.raises(ValueError, match=r"exe must be|key_env must be|login_dir must be"):
        License("a", "claude", kind=kind, key_env=key_env, login_dir=login_dir, exe=exe)
    with pytest.raises(ValueError, match=r"exe must be|key_env must be|login_dir must be"):
        routes_from(
            {"license": [{"name": "a", "provider": "claude", "kind": kind, "key_env": key_env, "login_dir": login_dir, "exe": exe}]}
        )


@pytest.mark.parametrize(
    ("kind", "key_env", "login_dir", "exe"),
    [
        ("subscription", "", "", ""),
        ("subscription", "", "/srv/logins/work", "claude"),
        ("subscription", "", "/srv/logins/..hidden", "claude-next.exe"),
        ("api_key", "ANTHROPIC_API_KEY", "", "claude_2"),
        ("api_key", "_KEY9", "", ""),
    ],
)
def test_a_license_takes_a_bare_program_a_key_name_and_an_absolute_login_folder(kind: str, key_env: str, login_dir: str, exe: str) -> None:
    built = License("a", "claude", kind=kind, key_env=key_env, login_dir=login_dir, exe=exe)
    assert (built.key_env, built.login_dir, built.exe) == (key_env, login_dir, exe)


ONE = {"name": "a", "provider": "claude"}


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"license": []},
        {"license": [{"name": "a", "provider": "claude"}], "licence": 1},
        {"license": [{"name": "a", "provider": "claude", "colour": "red"}]},
        {"license": [{"name": "a"}]},
        {"license": [{"name": "a", "provider": "claude", "credits": "yes"}]},
        {"license": [{"name": "a", "provider": "claude", "kind": "api_key"}]},
        {"license": [{"name": "a", "provider": "claude", "budget_usd": 5}]},
        {"license": [{"name": "a", "provider": "claude", "kind": "api_key", "key_env": "K", "budget_usd": "lots"}]},
        {"license": [{"name": "a", "provider": "claude", "parallel": 0}]},
        {"license": [{"name": "a/b", "provider": "claude"}]},
        {"license": [{"name": "a", "provider": "claude"}, {"name": "a", "provider": "codex"}]},
        {"license": [{"name": "a", "provider": "claude"}], "tiers": {"high": "opus"}},
        {"license": [{"name": "a", "provider": "claude"}], "wait_under_s": "soon"},
        {"license": [{"name": "a", "provider": "claude"}], "step_down": 1},
        {"license": "claude"},
        {"license": ["claude"]},
        {"license": [{"name": "", "provider": "claude"}]},
        {"license": [{"name": "a", "provider": ""}]},
        {"license": [{"name": "a", "provider": "claude", "exe": 7}]},
        {"license": [{"name": "a", "provider": "claude", "only": "opus"}]},
        {"license": [{"name": "a", "provider": "claude", "only": ["gpt-0"]}]},
        {"license": [{"name": "a", "provider": "claude", "parallel": True}]},
        {"license": [ONE], "training": {"zai": 1}},
        {"license": [ONE], "tiers": ["opus"]},
        {"license": [ONE], "tiers": {"low": ["local"]}},
        {"license": [ONE], "roles": ["build"]},
        {"license": [ONE], "roles": {"build": 2}},
        {"license": [ONE], "roles": {"build": "medium"}},
        {"license": [ONE], "models": {"alias": "local", "provider": "pi", "id": "box/some-model"}},
        {"license": [ONE], "models": ["local"]},
        {"license": [ONE], "models": [{"alias": "local", "provider": "pi"}]},
        {"license": [ONE], "models": [{"alias": "local", "id": "box/some-model"}]},
        {"license": [ONE], "models": [{"provider": "pi", "id": "box/some-model"}]},
        {"license": [ONE], "models": [{"alias": "local", "provider": "", "id": "box/some-model"}]},
        {"license": [ONE], "models": [{"alias": "Local", "provider": "pi", "id": "box/some-model"}]},
        {"license": [ONE], "models": [{"alias": "local", "provider": "pi", "id": 4}]},
        {"license": [ONE], "models": [{"alias": "local", "provider": "pi", "id": "x", "explicit": "yes"}]},
        {"license": [ONE], "models": [{"alias": "local", "provider": "pi", "id": "x", "premium": 1}]},
        {"license": [ONE], "models": [{"alias": "local", "provider": "pi", "id": "x", "note": 3}]},
        {"license": [ONE], "models": [{"alias": "local", "provider": "pi", "id": "x", "colour": "red"}]},
        {"license": [ONE], "models": [{"alias": "local", "provider": "pi", "id": "x"}, {"alias": "local", "provider": "pi", "id": "y"}]},
    ],
)
def test_a_wrong_configuration_fails(raw: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r"routes|license|tier|whole number|aliases|a role names"):
        routes_from(raw)


_ANY_FLOAT = st.floats(allow_nan=True, allow_infinity=True)
_MINUTES = st.integers(min_value=-(10**9), max_value=10**9)
_PACES = {"healthy", "watch", "will-run-out", "exhausted now", "gathering pace", "stale", "unknown"}


@given(_ANY_FLOAT, _MINUTES, st.none() | _ANY_FLOAT, _ANY_FLOAT)
def test_spare_is_never_true_for_a_window_under_a_week_a_missing_reset_or_usage_ahead_of_the_clock(
    used: float, minutes: int, resets_at: float | None, now: float
) -> None:
    answer = spare(used, minutes, resets_at, now)
    assert isinstance(answer, bool)
    if answer:
        assert resets_at is not None
        assert minutes >= 7 * 24 * 60
        elapsed = 1 - (resets_at - now) / (minutes * 60)
        assert 0.75 <= elapsed <= 1
        assert used <= elapsed * 100 - 25
    assert not spare(used, min(minutes, 7 * 24 * 60 - 1), resets_at, now)
    assert not spare(used, minutes, None, now)


@given(st.floats(min_value=0, max_value=1), st.floats(min_value=0, max_value=1), st.integers(min_value=1, max_value=8))
def test_spare_is_true_exactly_when_the_week_is_three_quarters_gone_and_usage_is_a_quarter_behind(
    gone: float, used_share: float, weeks: int
) -> None:
    minutes = weeks * 7 * 24 * 60
    resets_at = NOW + (1 - gone) * minutes * 60
    elapsed = 1 - (resets_at - NOW) / (minutes * 60)
    used = used_share * 100
    assert spare(used, minutes, resets_at, NOW) is (elapsed >= 0.75 and used <= elapsed * 100 - 25)
    assert not spare(max(used, elapsed * 100), minutes, resets_at, NOW)


@given(_ANY_FLOAT, _MINUTES, st.none() | _ANY_FLOAT, _ANY_FLOAT, _ANY_FLOAT)
def test_pace_always_answers_one_of_its_seven_words(used: float, minutes: int, resets_at: float | None, at: float, now: float) -> None:
    assert pace(used, minutes, resets_at, at, now) in _PACES


@given(
    st.floats(min_value=0, max_value=100),
    st.integers(min_value=1, max_value=8 * 7 * 24 * 60),
    st.floats(min_value=0, max_value=1),
    st.floats(min_value=0, max_value=2 * 3600),
)
def test_pace_of_a_live_window_is_known_and_a_full_one_is_exhausted_unless_the_reading_is_stale(
    used: float, minutes: int, gone: float, age: float
) -> None:
    at = NOW - age
    resets_at = at + (1 - gone) * minutes * 60 + age + 1
    word = pace(used, minutes, resets_at, at, NOW)
    assert word in _PACES
    if word not in {"unknown", "stale"} and used == 100:
        assert word == "exhausted now"
    if word in {"healthy", "watch", "will-run-out"}:
        assert pace(100.0, minutes, resets_at, at, NOW) == "exhausted now"
    assert pace(used, minutes, resets_at, NOW + 1, NOW) == "unknown"
    assert pace(used, minutes, NOW, at, NOW) == "unknown"
