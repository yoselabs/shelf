from __future__ import annotations

import pytest

from any_route import License, Pick, Project, Route, Routes, Wait, pick, pick_model, routes_from

NOW = 1_800_000_000.0
DAY = 86400
LICENSES = [
    {"name": "claude-plan", "provider": "claude"},
    {"name": "codex-plan", "provider": "codex"},
    {"name": "claude-key", "provider": "claude", "kind": "api_key", "key_env": "WORK_KEY"},
    {"name": "free", "provider": "deepseek"},
]
WORK = {
    "licenses": ["claude-key", "claude-plan"],
    "step_down": True,
    "roles": {"review": "high"},
    "tiers": {"high": ["fable", "opus"]},
}
RAW: dict[str, object] = {
    "license": LICENSES,
    "training": {"claude": "no"},
    "roles": {"review": "mid", "build": "mid"},
    "route": {"work": WORK, "open": {"licenses": ["free", "codex-plan", "claude-plan"], "allow_training": True}},
    "project": [
        {"root": "/srv/repos", "route": "open"},
        {"root": "/srv/repos/acme", "route": "work"},
        {"root": "/srv/repos/acme/vendor/toy"},
    ],
}
ROUTES = routes_from(RAW)


def _names(routes: Routes) -> list[str]:
    return [lic.name for lic in routes.licenses]


def _got(result: Pick | Wait) -> tuple[str, str]:
    assert isinstance(result, Pick)
    return result.license.name, result.model.alias


def test_a_route_is_its_licenses_in_its_own_order_with_its_own_tiers_roles_and_step_down() -> None:
    work = ROUTES.route("work")
    assert _names(work) == ["claude-key", "claude-plan"]
    assert (work.tier_for("review"), work.tier_for("build"), work.step_down) == ("high", "mid", True)
    assert (ROUTES.tier_for("review"), ROUTES.step_down) == ("mid", False)
    assert _got(pick(work, "high", {}, NOW)) == ("claude-key", "fable")
    assert _got(pick_model(work, "opus", {"claude-key": NOW + DAY}, NOW)) == ("claude-plan", "opus")
    assert (work.routes, work.projects, work.for_project("/elsewhere")) == ((), (), work)
    assert _got(pick(ROUTES, "high", {}, NOW)) == ("codex-plan", "sol")
    with pytest.raises(ValueError, match="no license can run model 'sol'"):
        pick_model(work, "sol", {}, NOW)
    with pytest.raises(ValueError, match="unknown route 'play'; one of work, open"):
        ROUTES.route("play")


@pytest.mark.parametrize(
    ("training", "route", "kept"),
    [
        ({}, {}, []),
        ({"claude": "no"}, {"allow_training": False}, ["claude-plan"]),
        ({"claude": "no", "codex": "unknown", "deepseek": "yes"}, {}, ["claude-plan"]),
        ({"claude": "no", "codex": "no", "deepseek": "no"}, {}, ["free", "codex-plan", "claude-plan"]),
        ({}, {"allow_training": True}, ["free", "codex-plan", "claude-plan"]),
        ({"deepseek": "yes"}, {"allow_training": True}, ["free", "codex-plan", "claude-plan"]),
    ],
)
def test_a_route_keeps_only_providers_that_do_not_train_unless_it_allows_training(
    training: dict[str, str], route: dict[str, object], kept: list[str]
) -> None:
    listed = {"licenses": ["free", "codex-plan", "claude-plan"]} | route
    routes = routes_from({"license": LICENSES, "training": training, "route": {"any": listed}})
    assert _names(routes.route("any")) == kept


@pytest.mark.parametrize(
    ("path", "licenses"),
    [
        ("/srv/repos/acme", ["claude-key", "claude-plan"]),
        ("/srv/repos/acme/", ["claude-key", "claude-plan"]),
        ("/srv/repos/acme/src/deep", ["claude-key", "claude-plan"]),
        ("/srv/repos/acme-fork", ["free", "codex-plan", "claude-plan"]),
        ("/srv/repos", ["free", "codex-plan", "claude-plan"]),
        ("/srv/repos/other/pkg", ["free", "codex-plan", "claude-plan"]),
        ("/srv/repos/acme/vendor/toy/src", ["claude-plan", "codex-plan", "claude-key", "free"]),
        ("/srv/repos/acme/vendor", ["claude-key", "claude-plan"]),
    ],
)
def test_the_longest_matching_project_root_decides_the_route(path: str, licenses: list[str]) -> None:
    assert _names(ROUTES.for_project(path)) == licenses


@pytest.mark.parametrize("path", ["/srv", "/srv/repo", "/", "/elsewhere/srv/repos/acme", "srv/repos/acme", ""])
def test_a_path_under_no_project_root_is_refused_once_projects_are_configured(path: str) -> None:
    with pytest.raises(ValueError, match="no project rule for"):
        ROUTES.for_project(path)
    bare = routes_from({"license": LICENSES, "route": {"work": WORK}})
    assert bare.for_project(path) is bare


def test_a_filter_applied_first_still_holds_inside_a_route() -> None:
    ready = ROUTES.where(lambda lic, _model: lic.name != "claude-key")
    assert _names(ready.route("work")) == ["claude-plan"]
    assert _names(ready.for_project("/srv/repos/acme")) == ["claude-plan"]
    assert _names(ROUTES.where(lambda lic, _model: lic.provider != "claude").route("work")) == []
    narrowed = ROUTES.where(lambda _lic, model: model.alias != "fable").route("work")
    assert _got(pick(narrowed, "high", {}, NOW)) == ("claude-key", "opus")


ONE = [{"name": "a", "provider": "claude"}]
TWO = [*ONE, {"name": "b", "provider": "claude"}, {"name": "k", "provider": "claude", "kind": "api_key", "key_env": "K"}]


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        ({"license": ONE, "route": [{"licenses": ["a"]}]}, "must be a table"),
        ({"license": ONE, "route": {"work": ["a"]}}, "must be a table"),
        ({"license": ONE, "route": {"work": {}}}, "licenses must be a list"),
        ({"license": ONE, "route": {"work": {"licenses": []}}}, "one license or more"),
        ({"license": ONE, "route": {"work": {"licenses": "a"}}}, "licenses must be a list"),
        ({"license": ONE, "route": {"work": {"licenses": [1]}}}, "licenses must be a list"),
        ({"license": ONE, "route": {"work": {"licenses": ["a"], "colour": "red"}}}, "unknown field colour"),
        ({"license": ONE, "route": {"": {"licenses": ["a"]}}}, "a route has a name"),
        ({"license": ONE, "route": {"work": {"licenses": ["a", "z"]}}}, "route 'work': unknown license z"),
        ({"license": ONE, "route": {"work": {"licenses": ["a", "a"]}}}, "a license is listed once"),
        ({"license": TWO, "route": {"work": {"licenses": ["a", "k", "b"]}}}, "one subscription license per provider"),
        ({"license": ONE, "route": {"work": {"licenses": ["a"], "allow_training": "yes"}}}, "allow_training must be true or false"),
        ({"license": ONE, "route": {"work": {"licenses": ["a"], "step_down": 0}}}, "step_down must be true or false"),
        ({"license": ONE, "route": {"work": {"licenses": ["a"], "roles": ["review"]}}}, "roles must be a table"),
        ({"license": ONE, "route": {"work": {"licenses": ["a"], "roles": {"review": 1}}}}, "must map a word to a word"),
        ({"license": ONE, "route": {"work": {"licenses": ["a"], "roles": {"review": "medium"}}}}, "route 'work': a role names a tier"),
        ({"license": ONE, "route": {"work": {"licenses": ["a"], "tiers": ["opus"]}}}, "tiers must be a table"),
        ({"license": ONE, "route": {"work": {"licenses": ["a"], "tiers": {"high": "opus"}}}}, "must be a list of aliases"),
        ({"license": ONE, "route": {"work": {"licenses": ["a"], "tiers": {"high": ["gpt-0"]}}}}, "route 'work': unknown alias in tier"),
        ({"license": ONE, "route": {"work": {"licenses": ["a"], "tiers": {"huge": ["opus"]}}}}, "route 'work': unknown tier"),
        ({"license": ONE, "route": {"work": {"licenses": ["a"], "tiers": {"high": ["opus", "opus"]}}}}, "duplicate alias in tier"),
        ({"license": ONE, "allow_training": True}, "unknown field allow_training"),
        ({"license": ONE, "project": {"root": "/srv/repos/acme"}}, "must be a list of tables"),
        ({"license": ONE, "project": ["/srv/repos/acme"]}, "must be a table"),
        ({"license": ONE, "project": [{}]}, "root is required"),
        ({"license": ONE, "project": [{"root": 3}]}, "root must be text"),
        ({"license": ONE, "project": [{"root": "/srv/repos/acme", "colour": "red"}]}, "unknown field colour"),
        ({"license": ONE, "project": [{"root": "/srv/repos/acme", "allow_training": True}]}, "unknown field allow_training"),
        ({"license": ONE, "project": [{"root": "repos/acme"}]}, "root must be an absolute path"),
        ({"license": ONE, "project": [{"root": "~/repos/acme"}]}, "root must be an absolute path"),
        ({"license": ONE, "project": [{"root": "/srv/repos/../acme"}]}, "root must be an absolute path"),
        ({"license": ONE, "project": [{"root": "/srv/repos/acme"}, {"root": "/srv/repos/acme/"}]}, "project roots must be unique"),
        ({"license": ONE, "project": [{"root": "/srv/repos/acme", "route": "work"}]}, "unknown route 'work'"),
        ({"license": ONE, "project": [{"root": "/srv/repos/acme", "route": ""}]}, "route must be text"),
        ({"license": ONE, "project": [{"root": "/srv/repos/acme", "route": 1}]}, "route must be text"),
    ],
)
def test_a_wrong_route_or_project_fails(raw: dict[str, object], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        routes_from(raw)


def test_routes_built_directly_are_held_to_the_same() -> None:
    plan, second = License("a", "claude"), License("b", "claude")
    with pytest.raises(ValueError, match="a route is named once"):
        Routes(licenses=(plan,), routes=(Route("work", ("a",)), Route("work", ("a",))))
    with pytest.raises(ValueError, match="one subscription license per provider"):
        Routes(licenses=(plan, second), routes=(Route("work", ("a", "b")),))
    with pytest.raises(ValueError, match="unknown route 'work'"):
        Routes(licenses=(plan,), projects=(Project("/srv/repos/acme", "work"),))
    with pytest.raises(ValueError, match="root must be an absolute path"):
        Project("repos/acme")
    built = Routes(
        licenses=(plan, second), routes=(Route("work", ("b",), allow_training=True),), projects=(Project("/srv/repos/acme", "work"),)
    )
    assert _names(built.for_project("/srv/repos/acme/src")) == ["b"]
