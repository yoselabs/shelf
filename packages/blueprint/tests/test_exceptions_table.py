"""Bare `blueprint` prints the exceptions table (ADR 0042, shelf-nbmm.221.4): each override and waiver with who decided, until
when, and whether it is live or dead; a declared fact and a ratchet baseline sit in the same list under their own kind."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint import exceptions_table
from blueprint.model import REGISTRY, Finding, failing, passing
from blueprint.model import check as register
from blueprint.profile import load_state
from blueprint.runner import run
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from collections.abc import Iterator

    from blueprint.testing import Repo

TODAY = date(2026, 12, 22)
_STATE = ".config/blueprint.toml"
_OWNER = 'decided_by = "owner"\nconfirmed_on = 2026-12-20\n'


@pytest.fixture
def scratch() -> Iterator[None]:
    before = list(REGISTRY)
    yield
    REGISTRY[:] = before


def _override(check_id: str, extra: str = "") -> str:
    return f'[[override]]\nid = "{check_id}"\nreason = "because"\nexpires = 2027-03-01\n{extra}'


def _entries(repo: Repo) -> dict[str, exceptions_table.Entry]:
    result = run(repo.root, env=repo.env, today=TODAY)
    return {e.id: e for e in exceptions_table.build(repo.root, load_state(repo.root, TODAY), result, TODAY)}


def test_a_needed_override_is_live_and_names_who_and_until_when(repo: Repo, scratch: None) -> None:
    @register("scratch.red", "red")
    def _red(_ctx: object) -> Finding:
        return failing("red", "fix")

    repo.write(_STATE, _override("scratch.red", _OWNER))
    got = _entries(repo)["scratch.red"]
    assert (got.kind, got.live, got.decided_by, got.until) == ("override", True, "owner", date(2027, 3, 1))


def test_an_override_whose_checkpoint_passes_without_it_is_dead(repo: Repo, scratch: None) -> None:
    @register("scratch.fine", "fine")
    def _fine(_ctx: object) -> Finding:
        return passing("fine")

    repo.write(_STATE, _override("scratch.fine", _OWNER))
    got = _entries(repo)["scratch.fine"]
    assert not got.live
    assert "passes without it" in got.why


def test_an_override_naming_no_checkpoint_is_dead(repo: Repo) -> None:
    repo.write(_STATE, _override("scratch.gone", _OWNER))
    got = _entries(repo)["scratch.gone"]
    assert not got.live
    assert "no checkpoint" in got.why


def test_an_expired_override_is_dead(repo: Repo, scratch: None) -> None:
    @register("scratch.red", "red")
    def _red(_ctx: object) -> Finding:
        return failing("red", "fix")

    repo.write(_STATE, _override("scratch.red", _OWNER).replace("2027-03-01", "2026-12-01"))
    assert not _entries(repo)["scratch.red"].live


def test_a_waiver_is_listed_and_an_unused_one_is_dead(repo: Repo, scratch: None) -> None:
    @register("scratch.fine", "fine")
    def _fine(_ctx: object) -> Finding:
        return passing("fine")

    repo.write(
        _STATE,
        '[[tool.blueprint.waivers]]\nid = "scratch.fine"\nreason = "wait"\nsince = 2026-12-01\nuntil = 2027-01-15\n' + _OWNER,
    )
    got = _entries(repo)["scratch.fine"]
    assert (got.kind, got.live) == ("waiver", False)


def test_a_detection_override_is_a_declared_fact_not_an_exception(repo: Repo) -> None:
    repo.write("evals/x.txt", "x")
    repo.write(_STATE, '[[override]]\nid = "detection"\nscope = "evals"\nreason = "fixtures"\nexpires = 2027-06-01\n')
    got = _entries(repo)["detection"]
    assert got.kind == "fact"
    assert got.live


def test_a_ratchet_baseline_is_listed_as_a_baseline(repo: Repo) -> None:
    repo.write(_STATE, '[[ratchet]]\nname = "ruff"\ncommand = ["true"]\nbaseline = true\n')
    got = _entries(repo)["ruff"]
    assert (got.kind, got.live) == ("baseline", True)


def test_only_overrides_and_waivers_count_as_exceptions(repo: Repo, scratch: None) -> None:
    @register("scratch.red", "red")
    def _red(_ctx: object) -> Finding:
        return failing("red", "fix")

    repo.write(
        _STATE,
        _override("scratch.red", _OWNER)
        + '[[override]]\nid = "detection"\nscope = "evals"\nreason = "f"\nexpires = 2027-06-01\n'
        + '[[ratchet]]\nname = "ruff"\ncommand = ["true"]\nbaseline = true\n',
    )
    assert exceptions_table.count(list(_entries(repo).values())) == 1


def test_bare_prints_the_table_with_a_dead_one_marked(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write(_STATE, _override("scratch.gone", _OWNER))
    repo.commit()
    out = run_cli(["--repo", str(repo.root)]).stdout
    assert "Exceptions:" in out
    section = out[out.index("Exceptions:") : out.index("Plan:")]
    assert "scratch.gone" in section
    assert "dead" in section
    assert "owner" in section
    assert "exceptions in effect: 0" in out
