"""The exception ceiling, carried over from task-loop's ratchet test."""

from __future__ import annotations

import pytest
from coupling_report import check_ceiling, check_strict, exception_lists

CONFIG = """[importlinter]
root_package = app

[importlinter:contract:no-http]
name = no http
type = forbidden
source_modules = app
forbidden_modules = http.server
unmatched_ignore_alerting = error
ignore_imports =
    app.dash -> http.server

[importlinter:contract:slice-app.agents]
name = slice
type = protected
protected_modules = app.agents.launch
allowed_importers = app.agents
unmatched_ignore_imports_alerting = error
ignore_imports =
    app.admit -> app.agents.launch
    app.attempt -> app.agents.launch
"""
APPROVED = {
    "importlinter:contract:no-http": {("app.dash", "http.server")},
    "importlinter:contract:slice-app.agents": {("app.admit", "app.agents.launch"), ("app.attempt", "app.agents.launch")},
}


def _approved() -> dict[str, set[tuple[str, str]]]:
    return {name: set(edges) for name, edges in APPROVED.items()}


def _extra(config: str, section: str, line: str) -> str:
    head, _, tail = config.partition(f"[{section}]")
    return (
        f"{head}[{section}]{tail}".replace("ignore_imports =\n", f"ignore_imports =\n    {line}\n", 1)
        if section.endswith("no-http")
        else config + f"    {line}\n"
    )


def test_the_committed_ceiling_passes() -> None:
    check_ceiling(CONFIG, _approved())
    check_strict(CONFIG)


@pytest.mark.parametrize(
    "edge",
    ["app.profile -> http.server", "app.* -> http.server", "app.dash -> http.*", "app.dash -> http.**", "app.dash http.server"],
)
def test_an_unapproved_or_wildcard_exception_fails(edge: str) -> None:
    with pytest.raises(AssertionError):
        check_ceiling(_extra(CONFIG, "importlinter:contract:no-http", edge), _approved())


def test_an_exception_cannot_move_to_another_contract() -> None:
    with pytest.raises(AssertionError, match="Exceptions grew"):
        check_ceiling(_extra(CONFIG, "importlinter:contract:slice-app.agents", "app.dash -> http.server"), _approved())


def test_an_unknown_exception_bearing_contract_fails() -> None:
    config = (
        CONFIG + "\n[importlinter:contract:unreviewed]\nignore_imports = app.profile -> http.server\nunmatched_ignore_alerting = error\n"
    )
    with pytest.raises(AssertionError, match="reviewed initial census"):
        check_ceiling(config, _approved())


def test_an_exception_set_in_default_fails() -> None:
    with pytest.raises(AssertionError, match="belong to a contract"):
        exception_lists("[DEFAULT]\nignore_imports = a.b -> c.d\n")


def test_the_ceiling_must_shrink_with_the_config() -> None:
    shrunk = CONFIG.replace("    app.attempt -> app.agents.launch\n", "")
    with pytest.raises(AssertionError, match="Remove resolved exceptions"):
        check_ceiling(shrunk, _approved())
    approved = _approved()
    approved["importlinter:contract:slice-app.agents"].discard(("app.attempt", "app.agents.launch"))
    check_ceiling(shrunk, approved)


def test_a_contract_with_every_exception_removed_leaves_the_census_with_it() -> None:
    config = CONFIG.replace("ignore_imports =\n    app.dash -> http.server\n", "")
    approved = _approved()
    with pytest.raises(AssertionError, match="Remove resolved exceptions"):
        check_ceiling(config, approved)
    del approved["importlinter:contract:no-http"]
    check_ceiling(config, approved)
    check_strict(config)


@pytest.mark.parametrize("alerting", ["warn", "none", None])
@pytest.mark.parametrize(
    ("section", "key"), [("no-http", "unmatched_ignore_alerting"), ("slice-app.agents", "unmatched_ignore_imports_alerting")]
)
def test_relaxed_or_implicit_unmatched_handling_fails(section: str, key: str, alerting: str | None) -> None:
    line = f"{key} = error\n"
    replaced = CONFIG.replace(line, "" if alerting is None else f"{key} = {alerting}\n")
    assert replaced != CONFIG
    with pytest.raises(AssertionError):
        check_strict(replaced)
    assert section


def test_inherited_unmatched_handling_fails() -> None:
    config = CONFIG.replace("unmatched_ignore_alerting = error\n", "", 1).replace(
        "[importlinter]\n", "[DEFAULT]\nunmatched_ignore_alerting = error\n\n[importlinter]\n"
    )
    with pytest.raises(AssertionError, match="explicitly per contract"):
        check_strict(config)
