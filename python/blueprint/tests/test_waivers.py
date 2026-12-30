from __future__ import annotations

import shlex
import sys
from dataclasses import replace
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.errors import BlueprintError
from blueprint.fix import Fix
from blueprint.model import REGISTRY, Context, Finding, Verdict, check, failing, not_applicable, not_checked, passing
from blueprint.runner import run
from python.blueprint.tests.apply_plan_support import audit_checks, fake_the_cli_tools

from blueprint import apply_write, floor_adoption, receipt, status, waiver_cleanup, waivers

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from blueprint.tally import Run
    from blueprint.testing import Repo

TODAY = date(2026, 12, 1)


def test_failed_stray_waiver_search_explains_why_it_has_no_notices(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    folder = tmp_path / "not-a-repository"
    folder.mkdir()
    assert waivers.stray(folder) == ()
    assert "stray waiver search" in caplog.text
    assert "not a git repository" in caplog.text


@pytest.fixture
def red_check() -> Iterator[None]:
    before = list(REGISTRY)

    @check("scratch.red", "always red")
    def _red(_ctx: object) -> Finding:
        return failing("red", "nothing")

    yield
    REGISTRY[:] = before


def _waive(repo: Repo, fields: str, wid: str = "scratch.red") -> None:
    since = "" if "since" in fields else 'since = "2026-12-01"\n'
    repo.write(".config/blueprint.toml", f'[[tool.blueprint.waivers]]\nid = "{wid}"\n{since}{fields}\n')


def _scratch(repo: Repo) -> Run:
    return run(repo.root, concern="scratch", env=repo.env, today=TODAY)


def test_a_waiver_passes_the_row_and_shows_the_days_left(repo: Repo, red_check: None) -> None:
    _waive(repo, 'reason = "fixed next release"\nuntil = "2026-12-31"')
    result = _scratch(repo)
    assert result.rows[0].verdict is Verdict.PASSING
    assert "waived until 2026-12-31 (30 days left): fixed next release" in result.rows[0].evidence
    assert result.problems == ()
    assert any("waiver `scratch.red`" in n and "30 days left" in n for n in result.notices)
    assert result.exit_code == 0


def test_the_waiver_table_form_in_the_toml_also_loads(repo: Repo, red_check: None) -> None:
    repo.write(
        ".config/blueprint.toml",
        '[tool.blueprint]\nwaivers = [{ id = "scratch.red", reason = "r", since = 2026-12-01, until = 2026-12-31 }]\n',
    )
    assert _scratch(repo).rows[0].verdict is Verdict.PASSING


def test_an_expired_waiver_fails_the_run_and_excuses_nothing(repo: Repo, red_check: None) -> None:
    _waive(repo, 'reason = "r"\nsince = "2026-10-01"\nuntil = "2026-11-30"')
    result = _scratch(repo)
    assert result.rows[0].verdict is Verdict.FAILING
    assert any("expired 2026-11-30" in p for p in result.problems)
    assert result.exit_code == 1


def test_a_waiver_on_its_last_day_still_holds(repo: Repo, red_check: None) -> None:
    _waive(repo, 'reason = "r"\nuntil = "2026-12-01"')
    result = _scratch(repo)
    assert result.rows[0].verdict is Verdict.PASSING
    assert "0 days left" in result.rows[0].evidence


@pytest.mark.parametrize("reason", ['reason = ""', 'reason = "   "', ""])
def test_a_waiver_without_a_reason_fails(repo: Repo, red_check: None, reason: str) -> None:
    _waive(repo, f'{reason}\nuntil = "2026-12-31"')
    result = _scratch(repo)
    assert result.rows[0].verdict is Verdict.FAILING
    assert any("no reason" in p for p in result.problems)


def test_a_waiver_more_than_ninety_days_out_fails(repo: Repo, red_check: None) -> None:
    _waive(repo, 'reason = "r"\nuntil = "2027-03-02"')
    result = _scratch(repo)
    assert result.rows[0].verdict is Verdict.FAILING
    assert any("90 days" in p for p in result.problems)


def test_a_waiver_exactly_ninety_days_out_holds(repo: Repo, red_check: None) -> None:
    _waive(repo, 'reason = "r"\nuntil = "2027-03-01"')
    assert _scratch(repo).rows[0].verdict is Verdict.PASSING


@pytest.mark.parametrize("until", ["", 'until = "soon"', "until = 5"])
def test_a_waiver_without_a_usable_date_fails(repo: Repo, red_check: None, until: str) -> None:
    _waive(repo, f'reason = "r"\n{until}')
    result = _scratch(repo)
    assert result.rows[0].verdict is Verdict.FAILING
    assert any("until" in p for p in result.problems)


def test_a_waiver_for_an_unknown_checkpoint_fails(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_checks(monkeypatch)
    _waive(repo, 'reason = "r"\nuntil = "2026-12-31"', wid="gate.no-such-row")
    result = run(repo.root, env=repo.env, today=TODAY)
    assert any("gate.no-such-row" in p and "not a checkpoint" in p for p in result.problems)
    assert result.exit_code == 1


def test_a_waiver_for_a_known_checkpoint_the_repo_does_not_run_is_not_unknown(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_checks(monkeypatch)
    _waive(repo, 'reason = "r"\nuntil = "2026-12-31"', wid="stack.python-uv.linter")
    assert not [p for p in run(repo.root, env=repo.env, today=TODAY).problems if "not a checkpoint" in p]


def test_a_datetime_until_parses_instead_of_crashing(repo: Repo, red_check: None) -> None:
    _waive(repo, 'reason = "r"\nuntil = 2026-12-31T00:00:00Z')
    result = _scratch(repo)
    assert result.rows[0].verdict is Verdict.PASSING
    assert "until 2026-12-31" in result.rows[0].evidence


def test_a_waiver_without_since_fails(repo: Repo, red_check: None) -> None:
    repo.write(".config/blueprint.toml", '[[tool.blueprint.waivers]]\nid = "scratch.red"\nreason = "r"\nuntil = "2026-12-31"\n')
    result = _scratch(repo)
    assert result.rows[0].verdict is Verdict.FAILING
    assert any("since" in p for p in result.problems)


def test_a_renewal_cannot_stretch_past_ninety_days_from_since(repo: Repo, red_check: None) -> None:
    _waive(repo, 'reason = "r"\nsince = "2026-10-01"\nuntil = "2027-01-15"')
    result = _scratch(repo)
    assert result.rows[0].verdict is Verdict.FAILING
    assert any("since" in p and "90" in p for p in result.problems)


def test_a_since_in_the_future_or_after_until_fails(repo: Repo, red_check: None) -> None:
    _waive(repo, 'reason = "r"\nsince = "2026-12-20"\nuntil = "2026-12-31"')
    result = _scratch(repo)
    assert result.rows[0].verdict is Verdict.FAILING
    assert any("future" in p for p in result.problems)


def test_a_waiver_does_not_turn_not_checked_into_a_pass(repo: Repo) -> None:
    before = list(REGISTRY)

    @check("scratch.blind", "cannot judge")
    def _blind(_ctx: object) -> Finding:
        return not_checked("tool missing")

    try:
        _waive(repo, 'reason = "r"\nuntil = "2026-12-31"', wid="scratch.blind")
        row = _scratch(repo).rows[0]
    finally:
        REGISTRY[:] = before
    assert row.verdict is Verdict.NOT_CHECKED
    assert "waiver ignored" in row.evidence


def test_a_waiver_on_a_passing_row_is_reported_unused(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    before = list(REGISTRY)

    @check("scratch.green", "always green")
    def _green(_ctx: object) -> Finding:
        return passing("fine")

    audit_checks(monkeypatch, "scratch.green")
    try:
        _waive(repo, 'reason = "r"\nuntil = "2026-12-31"', wid="scratch.green")
        result = run(repo.root, env=repo.env, today=TODAY)
    finally:
        REGISTRY[:] = before
    assert any("waiver `scratch.green` is unused" in n for n in result.notices)


def test_a_waiver_in_a_toml_the_audit_does_not_read_is_named(repo: Repo, red_check: None, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_checks(monkeypatch, "scratch.red")
    repo.write("notes/waivers.toml", '[[tool.blueprint.waivers]]\nid = "scratch.red"\n')
    result = run(repo.root, env=repo.env, today=TODAY)
    assert any("notes/waivers.toml" in n and "not read" in n for n in result.notices)


@pytest.mark.parametrize("outcome", ["passing", "failing", "not_checked", "not_applicable", "audit_only"])
def test_the_plan_deletes_only_waivers_proven_unused(repo: Repo, outcome: str) -> None:
    before = list(REGISTRY)
    findings = {
        "passing": passing("fixed"),
        "failing": failing("still broken", "fix it"),
        "not_checked": not_checked("tool missing"),
        "not_applicable": not_applicable("temporarily absent"),
        "audit_only": passing("fixed"),
    }

    @check("scratch.cleanup", "upgrade checkpoint", audit_only=outcome == "audit_only")
    def _checkpoint(_ctx: object) -> Finding:
        return findings[outcome]

    try:
        _waive(repo, 'reason = "r"\nuntil = "2026-12-31"', wid="scratch.cleanup")
        original = (repo.root / ".config/blueprint.toml").read_bytes()
        planned = status.judged(repo.root, repo.env, audit=False, concern="scratch")
        found = status.build(repo.root, repo.env, planned.run, planned.fixable)
        deletion = any("delete unused waiver" in step for step in found.writes)
        assert deletion is (outcome == "passing")
        assert (repo.root / ".config/blueprint.toml").read_bytes() == original
        if outcome != "passing":
            assert not any("is unused" in notice for notice in planned.run.notices)
    finally:
        REGISTRY[:] = before


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_unused_waiver_deletion_preserves_every_other_byte_and_is_digest_bound(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, newline: str
) -> None:
    before = list(REGISTRY)
    fake_the_cli_tools(repo, monkeypatch)
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write(".config/mise.toml", "[tools]\n")

    @check("scratch.green", "fixed after upgrade")
    def _green(_ctx: object) -> Finding:
        return passing("fixed")

    @check("scratch.red", "still needs its waiver")
    def _red(_ctx: object) -> Finding:
        return failing("broken", "fix it")

    audit_checks(monkeypatch, "scratch.green", "scratch.red", "layout.exceptions-confirmed")
    prefix = "# café\n[settings]\nno-hooks = true\n\n"
    dead = (
        '[[tool."blueprint".waivers]] # obsolete\nid = "scratch.green"\n'
        'reason = """old workaround\n[[tool.blueprint.waivers]]\n"""\nsince = 2026-12-01\nuntil = 2026-12-31\n'
    )
    suffix = (
        '\n# retain this\n[[tool.blueprint.waivers]]\nid = "scratch.red"\n'
        'reason = "still needed"\nsince = 2026-12-01\nuntil = 2026-12-31\n\n'
        '[[override]]\nid = "scratch.other"\nreason = "keep"\n\n'
        '[[approval]]\nrule = "keep"\nreason = "untouched"\n'
    )
    path = repo.root / ".config/blueprint.toml"
    repo.write(".config/blueprint.toml", "")
    path.write_bytes((prefix + dead + suffix).replace("\n", newline).encode())
    repo.write(".config/blueprint/allow.toml", "# keep\n")
    original = path.read_bytes()
    try:
        planned = status.judged(repo.root, repo.env, audit=False, concern=None)
        found = status.build(repo.root, repo.env, planned.run, planned.fixable)
        assert len(planned.run.waiver_deletions) == 1
        assert planned.run.waiver_deletions[0].ids == ("scratch.green",)
        assert path.read_bytes() == original
        assert "delete unused waiver" in status.text(found)
        assert next(r for r in planned.run.rows if r.id == "layout.exceptions-confirmed").verdict.is_bad
        for changed in (original.replace(b"old workaround", b"changed workaround"), original.replace(b"# ", b"# drift ", 1)):
            path.write_bytes(changed)
            assert status.apply(repo.root, repo.env, found.digest) == 2
            assert path.read_bytes() == changed
        path.write_bytes(original)
        assert status.apply(repo.root, repo.env, found.digest) in {0, 1}
        assert path.read_bytes() == (prefix + suffix).replace("\n", newline).encode()
        assert (repo.root / ".config/blueprint/allow.toml").read_bytes() == b"# keep\n"
    finally:
        REGISTRY[:] = before


def test_deleting_the_last_unused_waiver_clears_owner_confirmation_in_the_prediction(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    before = list(REGISTRY)

    @check("scratch.green", "fixed")
    def _green(_ctx: object) -> Finding:
        return passing("fixed")

    audit_checks(monkeypatch, "scratch.green", "layout.exceptions-confirmed")
    try:
        _waive(repo, 'reason = "r"\nuntil = "2026-12-31"', wid="scratch.green")
        raw = run(repo.root, env=repo.env)
        assert next(r for r in raw.rows if r.id == "layout.exceptions-confirmed").verdict.is_bad
        planned = status.judged(repo.root, repo.env, audit=False, concern=None)
        assert next(r for r in planned.run.rows if r.id == "layout.exceptions-confirmed").verdict is Verdict.PASSING
        assert len(planned.run.waiver_deletions) == 1
        waiver_cleanup.write(repo.root, planned.run.waiver_deletions)
        assert not (repo.root / ".config/blueprint.toml").read_bytes()
    finally:
        REGISTRY[:] = before


def test_a_waiver_needed_before_the_upgrade_is_deleted_by_the_predicted_plan(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    before = list(REGISTRY)

    @check("scratch.upgrade", "the upgraded repo has rendered gate parts")
    def _upgraded(ctx: Context) -> Finding:
        return passing("installed") if ctx.path(".config/blueprint/base.just").exists() else failing("old pin", "upgrade")

    audit_checks(monkeypatch, "scratch.upgrade", "layout.exceptions-confirmed")
    try:
        repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
        _waive(repo, 'reason = "r"\nuntil = "2026-12-31"', wid="scratch.upgrade")
        assert _scratch(repo).rows[0].excused == "waiver"
        planned = status.judged(repo.root, repo.env, audit=False, concern=None)
        assert planned.run.waiver_deletions[0].ids == ("scratch.upgrade",)
        assert next(r for r in planned.run.rows if r.id == "layout.exceptions-confirmed").verdict is Verdict.PASSING
        assert not (repo.root / ".config/blueprint/base.just").exists()
        assert b"scratch.upgrade" in (repo.root / ".config/blueprint.toml").read_bytes()
    finally:
        REGISTRY[:] = before


@pytest.mark.usefixtures("red_check")
@pytest.mark.parametrize(
    ("project", "other", "excused", "delete"),
    [
        ("", Verdict.PASSING, "", True),
        ("", Verdict.NOT_CHECKED, "", False),
        ("", Verdict.NOT_APPLICABLE, "", False),
        ("", Verdict.FAILING, "", False),
        ("web", Verdict.FAILING, "", True),
        ("missing", Verdict.PASSING, "", False),
        ("", Verdict.PASSING, "override", False),
        ("", Verdict.PASSING, "waiver", False),
    ],
)
def test_waiver_cleanup_requires_every_matching_project_to_pass_without_an_excuse(
    repo: Repo, project: str, other: Verdict, excused: str, *, delete: bool
) -> None:
    _waive(repo, f'reason = "r"\nuntil = "2026-12-31"\nproject = "{project}"')
    row = _scratch(repo).rows[0]
    rows = (
        replace(row, project="web", verdict=Verdict.PASSING, excused=excused),
        replace(row, project="api", verdict=other, excused=excused),
    )
    assert bool(waiver_cleanup.plan(repo.root, rows)) is delete


def test_apply_keeps_config_edits_from_earlier_stages_when_deleting_a_waiver(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    before = list(REGISTRY)
    fake_the_cli_tools(repo, monkeypatch)
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write(".config/mise.toml", "[tools]\n")
    prefix = "[settings]\nno-hooks = true\n"
    dead = '[[tool.blueprint.waivers]]\nid = "scratch.green"\nreason = "r"\nsince = 2026-12-01\nuntil = 2026-12-31\n'
    repo.write(".config/blueprint.toml", prefix + dead)

    def update(_ctx: Context) -> Fix:
        return Fix(edits={".config/blueprint.toml": lambda text: text.replace("no-hooks = true", "no-hooks = true\nbeads = false")})

    @check("scratch.state", "update config", fix=update)
    def _state(ctx: Context) -> Finding:
        return passing("updated") if "beads = false" in ctx.path(".config/blueprint.toml").read_text() else failing("old config", "update")

    @check("scratch.green", "fixed")
    def _green(_ctx: Context) -> Finding:
        return passing("fixed")

    try:
        deletions = waiver_cleanup.plan(repo.root, _scratch(repo).rows)
        assert deletions
        applied = apply_write.write_plan(repo.root, repo.env, frozenset(), apply_write.Changes({"scratch.state": "update"}, deletions), {})
        assert applied.written
        assert (repo.root / ".config/blueprint.toml").read_bytes() == prefix.replace(
            "no-hooks = true", "no-hooks = true\nbeads = false"
        ).encode()
    finally:
        REGISTRY[:] = before


@pytest.mark.usefixtures("red_check")
@pytest.mark.parametrize("delete", [False, True], ids=["shelf-qoh5.24-no-waivers", "shelf-qoh5.24-delete-waiver"])
def test_apply_receipts_only_the_waiver_cleanup_writes(repo: Repo, monkeypatch: pytest.MonkeyPatch, *, delete: bool) -> None:
    fake_the_cli_tools(repo, monkeypatch)
    repo.write(
        "pyproject.toml",
        '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
        '[tool.uv.sources]\nblueprint = { git = "https://github.com/yoselabs/shelf", '
        'subdirectory = "packages/blueprint", tag = "blueprint-v0.1.0" }\n',
    )
    repo.write(".config/mise.toml", "[tools]\n")
    repo.fake_tool(repo.bin_dir / "mise", '[{"version": "1.0.0"}]')
    (repo.bin_dir / "uv").write_text(
        '#!/bin/sh\ncase "$*" in *"gate render") exit 0;; esac\n'
        f'if [ "$5" = adopt ]; then\nexec {shlex.quote(sys.executable)} -m blueprint gate adopt\nfi\nexit 1\n',
        encoding="utf-8",
    )
    unmarked = repo.write("tests/test_forbidden_word.py", "# remove during adoption\nvalue = 1\n")
    repo.write("tests/__init__.py", "")
    if delete:
        _waive(repo, 'reason = "r"\nuntil = "2026-12-31"')
        row = replace(_scratch(repo).rows[0], verdict=Verdict.PASSING, excused="")
        deletions = waiver_cleanup.plan(repo.root, (row,))
        assert deletions
    else:
        deletions = ()

    assert floor_adoption.due(repo.root, TODAY)
    applied = apply_write.write_plan(repo.root, repo.env, frozenset(), apply_write.Changes({}, deletions), {})
    assert applied.written
    assert unmarked.read_text(encoding="utf-8") == "value = 1\n"
    recorded = receipt.load(repo.root)
    assert {rel for rel, entry in recorded.items() if entry.row == "waivers.delete-unused"} == (
        {".config/blueprint.toml"} if delete else set()
    )
    assert "tests/test_forbidden_word.py" not in recorded
    assert "tests/test_forbidden_word.py" not in (repo.root / receipt.FILE).read_text(encoding="utf-8")
    assert recorded["pyproject.toml"].row == "init.write-files"
    assert all(entry.sha256 == receipt.digest(repo.root, rel) for rel, entry in recorded.items())


@pytest.mark.usefixtures("red_check")
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("change", ["reorder", "other-project", "new-waiver", "table-edit", "missing", "duplicate"])
def test_waiver_cleanup_verifies_only_the_planned_id_and_project(repo: Repo, change: str, newline: str) -> None:
    prefix = "# retained\n[settings]\nno-hooks = true\n\n"
    target = '[[tool.blueprint.waivers]]\nid = "scratch.red"\nproject = "web"\nreason = "r"\nsince = 2026-12-01\nuntil = 2026-12-31\n'
    other = target.replace('project = "web"', 'project = "api"')
    repo.write(".config/blueprint.toml", (prefix + target + other).replace("\n", newline))
    row = replace(_scratch(repo).rows[0], verdict=Verdict.PASSING, excused="", project="web")
    deletions = waiver_cleanup.plan(repo.root, (row,))
    assert deletions
    changed = {
        "reorder": prefix + other + target,
        "other-project": prefix + target + other.replace('reason = "r"', 'reason = "updated"'),
        "new-waiver": prefix + target + other + other.replace('id = "scratch.red"', 'id = "scratch.new"'),
        "table-edit": prefix + target.replace('reason = "r"', 'reason = "changed"') + other,
        "missing": prefix + other,
        "duplicate": prefix + target + target + other,
    }[change].replace("\n", newline)
    path = repo.root / ".config/blueprint.toml"
    path.write_bytes(changed.encode())
    if change in {"table-edit", "missing", "duplicate"}:
        with pytest.raises(BlueprintError, match="waiver"):
            waiver_cleanup.write(repo.root, deletions)
        assert path.read_bytes() == changed.encode()
    else:
        waiver_cleanup.write(repo.root, deletions)
        assert path.read_bytes() == changed.replace(target.replace("\n", newline), "", 1).encode()
