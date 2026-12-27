from __future__ import annotations

import pytest

from any_route import DEFAULT, Catalog, Model


def test_the_default_tiers_keep_their_order_and_leave_explicit_models_out() -> None:
    assert [m.alias for m in DEFAULT.tier("high")] == ["sol", "opus", "astra", "fable"]
    assert [m.alias for m in DEFAULT.tier("mid")] == ["sol", "sonnet"]
    assert [m.alias for m in DEFAULT.tier("low")] == ["luna", "haiku", "deepseek", "grok", "glm"]
    listed = DEFAULT.override(tiers={"low": ["pi", "haiku"]})
    assert [m.alias for m in listed.tier("low")] == ["haiku"]
    assert [(m.alias, m.id) for m in DEFAULT.models if m.explicit or m.provider == "pi"] == [("pi", "")]


def test_a_selector_is_an_alias_a_model_id_or_provider_and_id() -> None:
    assert DEFAULT.resolve(" Opus ").id == "claude-opus-5-6"
    assert DEFAULT.resolve("gpt-6-luna").alias == "luna"
    assert DEFAULT.resolve("codex:gpt-6.1-sol").alias == "sol"
    new = DEFAULT.resolve("claude:claude-next")
    assert (new.provider, new.id, new.explicit) == ("claude", "claude-next", True)
    assert DEFAULT.resolve("local:tiny", providers=("local",)).provider == "local"
    with pytest.raises(ValueError, match="unknown model"):
        DEFAULT.resolve("nope:tiny")
    with pytest.raises(ValueError, match="unknown model"):
        DEFAULT.resolve("gpt-0")


def test_an_override_replaces_whole_tiers_and_refuses_what_it_does_not_know() -> None:
    mine = DEFAULT.override(tiers={"high": ["opus", "fable"], "low": []}, training={"zai": "no"})
    assert [m.alias for m in mine.tier("high")] == ["opus", "fable"]
    assert mine.tier("low") == ()
    assert [m.alias for m in mine.tier("mid")] == ["sol", "sonnet"]
    assert (mine.trains("zai"), mine.trains("pi"), mine.trains("claude")) == ("no", "no", "unknown")
    assert (mine.tier_of("opus"), mine.tier_of("sol"), mine.tier_of("pi")) == ("high", "mid", "")
    for bad in ({"huge": ["opus"]}, {"high": ["gpt-0"]}, {"high": ["opus", "opus"]}):
        with pytest.raises(ValueError, match="tier"):
            DEFAULT.override(tiers=bad)
    with pytest.raises(ValueError, match="training"):
        DEFAULT.override(training={"zai": "maybe"})


def test_aliases_are_unique_and_lower_case() -> None:
    with pytest.raises(ValueError, match="aliases"):
        Catalog(models=(Model("a", "p", "x"), Model("a", "p", "y")), tiers={})
    with pytest.raises(ValueError, match="aliases"):
        Catalog(models=(Model("Big", "p", "x"),), tiers={})


def test_an_override_adds_a_model_or_replaces_the_one_of_the_same_alias() -> None:
    local = Model("local", "pi", "box/some-model", explicit=True, note="mine")
    mine = DEFAULT.override(
        models=[local, Model("opus", "claude", "claude-opus-next")], tiers={"low": ["local", "haiku"], "high": ["opus"]}
    )
    assert mine.model("local") == local
    assert mine.resolve("box/some-model") == local
    assert [m.alias for m in mine.tier("low")] == ["haiku"]
    assert [m.id for m in mine.tier("high")] == ["claude-opus-next"]
    assert [m.alias for m in mine.models] == [*(m.alias for m in DEFAULT.models), "local"]
    assert DEFAULT.model("opus").id == "claude-opus-5-6"
    named = DEFAULT.override(models=[Model("local", "pi", "box/some-model")], tiers={"low": ["local"]})
    assert [m.alias for m in named.tier("low")] == ["local"]


@pytest.mark.parametrize(
    "models",
    [
        [Model("local", "pi", "a"), Model("local", "pi", "b")],
        [Model("Local", "pi", "a")],
        [Model("", "pi", "a")],
    ],
)
def test_an_override_refuses_a_model_the_catalogue_would_refuse(models: list[Model]) -> None:
    with pytest.raises(ValueError, match="aliases"):
        DEFAULT.override(models=models)
