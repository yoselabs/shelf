from __future__ import annotations

import json
import subprocess
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.__main__ import main
from blueprint.model import REGISTRY, Check, Context, Finding, FixedBy, Profile, Verdict, check, failing, not_checked, passing
from blueprint.report import clip
from blueprint.runner import active, run, run_audit, set_hash
from blueprint.tally import Row, Run

from blueprint import report

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from blueprint.testing import Repo


@pytest.fixture
def scratch_concern() -> Iterator[None]:
    before = list(REGISTRY)
    yield
    REGISTRY[:] = before


@pytest.mark.parametrize(
    ("finding", "verdict"),
    [
        (passing("ok"), Verdict.PASSING),
        (failing("bad", "fix"), Verdict.FAILING),
        (Finding(set_up=False, working=None, evidence="absent"), Verdict.NOT_SET_UP),
        (not_checked("no tool"), Verdict.NOT_CHECKED),
        (Finding(set_up=True, working=None, evidence="half"), Verdict.NOT_CHECKED),
        (Finding(set_up=None, working=None, evidence="n/a", applicable=False), Verdict.NOT_APPLICABLE),
    ],
)
def test_the_two_answers_give_one_verdict(finding: Finding, verdict: Verdict) -> None:
    assert finding.verdict is verdict


def test_a_crashing_check_and_an_evidence_free_pass_are_both_not_checked(repo: Repo, scratch_concern: None) -> None:
    @check("scratch.crash", "crashes")
    def _crash(_ctx: object) -> Finding:
        msg = "boom"
        raise RuntimeError(msg)

    @check("scratch.silent", "passes with nothing to show")
    def _silent(_ctx: object) -> Finding:
        return passing("  ")

    rows = {r.id: r for r in run(repo.root, concern="scratch", env=repo.env).rows}
    assert rows["scratch.crash"].verdict is Verdict.NOT_CHECKED
    assert "boom" in rows["scratch.crash"].evidence
    assert rows["scratch.silent"].verdict is Verdict.NOT_CHECKED


def test_invalid_toml_cannot_be_judged_as_an_empty_configuration(repo: Repo, scratch_concern: None) -> None:
    @check("scratch.config", "configuration contains no forbidden setting")
    def _config(ctx: Context) -> Finding:
        return failing("forbidden", "remove it") if ctx.toml("settings.toml").get("forbidden") else passing("no forbidden setting")

    repo.write("settings.toml", "forbidden = [")
    row = run(repo.root, concern="scratch", env=repo.env).rows[0]
    assert row.verdict is Verdict.NOT_CHECKED
    assert "settings.toml" in row.evidence


@pytest.mark.parametrize("scope", ["", "src/x.py"], ids=["unscoped", "scoped"])
@pytest.mark.parametrize("outcome", ["unchecked", "crash", "no-evidence"])
def test_an_override_preserves_not_checked_and_exit_code(repo: Repo, scratch_concern: None, scope: str, outcome: str) -> None:
    @check("scratch.unchecked", "cannot judge")
    def _unchecked(_ctx: object) -> Finding:
        if outcome == "crash":
            msg = "tool crashed"
            raise RuntimeError(msg)
        return passing("  ") if outcome == "no-evidence" else not_checked("tool unavailable")

    repo.write(
        ".config/blueprint.toml",
        f'[[override]]\nid = "scratch.unchecked"\nscope = "{scope}"\nreason = "accepted exception"\nexpires = 2027-01-01\n',
    )
    result = run(repo.root, concern="scratch", env=repo.env, today=date(2026, 12, 31))
    assert result.problems == ()
    assert (result.rows[0].verdict, result.exit_code) == (Verdict.NOT_CHECKED, 2)
    assert json.loads(report.as_json(result))["rows"][0]["verdict"] == "not checked"
    assert not any("excuses nothing" in notice for notice in result.notices)


def test_an_override_passes_until_it_expires(repo: Repo, scratch_concern: None) -> None:
    @check("scratch.red", "always red")
    def _red(_ctx: object) -> Finding:
        return failing("red", "nothing")

    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "scratch.red"\ncode = "not-applicable"\nreason = "no CI by design"\nexpires = 2027-01-01\n',
    )
    before = run(repo.root, concern="scratch", env=repo.env, today=date(2026, 12, 31)).rows[0]
    after = run(repo.root, concern="scratch", env=repo.env, today=date(2027, 1, 2)).rows[0]
    assert before.verdict is Verdict.PASSING
    assert "no CI by design" in before.evidence
    assert after.verdict is Verdict.FAILING
    assert "expired" in after.evidence


def test_an_override_with_an_unknown_code_does_not_count(repo: Repo, scratch_concern: None) -> None:
    @check("scratch.red", "always red")
    def _red(_ctx: object) -> Finding:
        return failing("red", "nothing")

    repo.write(".config/blueprint.toml", '[[override]]\nid = "scratch.red"\ncode = "because"\nreason = "x"\nexpires = 2099-01-01\n')
    assert run(repo.root, concern="scratch", env=repo.env).rows[0].verdict is Verdict.FAILING


def _row(verdict: Verdict) -> Row:
    return Row("x.y", "x", "s", verdict, None, None, "e", "", report.FixedBy.AGENT)


@pytest.mark.parametrize(
    ("verdicts", "code"),
    [
        ([Verdict.PASSING, Verdict.NOT_APPLICABLE], 0),
        ([Verdict.PASSING, Verdict.NOT_CHECKED], 2),
        ([Verdict.NOT_CHECKED, Verdict.FAILING], 1),
        ([Verdict.NOT_SET_UP], 1),
    ],
)
def test_exit_code_never_passes_what_was_not_checked(verdicts: list[Verdict], code: int) -> None:
    profile = Profile("application", (), (), (), None)
    assert Run(profile, "h", tuple(_row(v) for v in verdicts), ()).exit_code == code


def test_the_set_hash_moves_when_a_check_is_versioned() -> None:
    a = Check("x.a", "x", "s", run=lambda _c: passing("e"))
    b = Check("x.b", "x", "s", run=lambda _c: passing("e"))
    b2 = Check("x.b", "x", "s", run=lambda _c: passing("e"), version=2)
    assert set_hash([a, b]) == set_hash([b, a])
    assert set_hash([a, b]) != set_hash([a, b2])


def test_checks_are_selected_by_profile() -> None:
    no_tracker = Profile("application", (), (), ("python-uv",), None)
    beads = Profile("application", (), (), ("python-uv",), "beads")
    assert "backlog.strict-config" not in {c.id for c in active(no_tracker)}
    assert "backlog.strict-config" in {c.id for c in active(beads)}


def test_the_profile_reads_stacks_and_takes_declared_values(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n')
    repo.write("uv.lock", "")
    repo.write("src/App/App.csproj", "<Project/>")
    repo.write(".config/blueprint.toml", '[profile]\nkind = "application"\nsurfaces = ["cli"]\ntraits = ["stores-data"]\n')
    profile = run(repo.root, env=repo.env).profile
    assert profile.stacks == ("python-uv", "dotnet")
    assert profile.surfaces == ("cli",)
    assert profile.traits == ("stores-data",)


def test_write_produces_one_table_per_concern(repo: Repo) -> None:
    result = run(repo.root, env=repo.env)
    paths = report.write(result, repo.root, date(2026, 10, 10))
    concerns = ("gate", "backlog", "secrets", "hooks", "stack", "layout", "agents", "workflows", "tools", "dev")
    assert {p.name for p in paths} == {"README.md", *(f"{c}.md" for c in concerns)}
    text = (repo.root / ".config/blueprint/reports/gate.md").read_text()
    assert "| | checkpoint | set up | working | evidence | remediation | fixed by |" in text
    assert "`gate.one-command`" in text


def test_write_removes_the_report_of_a_concern_that_no_longer_applies(repo: Repo) -> None:
    result = run(repo.root, env=repo.env)
    report.write(result, repo.root, date(2026, 10, 10))
    stale = repo.root / ".config/blueprint/reports/stack-shell.md"
    stale.write_text(
        "# Blueprint: stack/shell (Stack-specific)\n\nWritten by `blueprint check --write` on 2026-10-09; rewritten on every run.\n"
    )
    own = repo.root / ".config/blueprint/reports/notes.md"
    own.write_text("# Notes the owner keeps here\n")
    report.write(result, repo.root, date(2026, 10, 10))
    assert not stale.exists()
    assert own.exists()


def test_a_run_of_one_concern_keeps_the_other_reports(repo: Repo) -> None:
    report.write(run(repo.root, env=repo.env), repo.root, date(2026, 10, 10))
    report.write_concern(run(repo.root, concern="gate", env=repo.env), repo.root, date(2026, 10, 10))
    assert (repo.root / ".config/blueprint/reports/backlog.md").exists()


def test_the_cli_prints_json_and_exits_with_the_runs_code(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--repo", str(repo.root), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert code == 1
    assert data["state"] == "needs-setup" or data["state"]
    assert {"detected", "writes", "digest", "not_run"} <= set(data)


def test_red_rows_from_a_provisional_profile_reach_the_reports_as_owner_rows(repo: Repo) -> None:
    repo.write("global.json", '{"sdk": {"version": "10.0.301", "rollForward": "latestPatch"}}')
    repo.write(
        "Directory.Build.props",
        "<Project><PropertyGroup><RestorePackagesWithLockFile>true</RestorePackagesWithLockFile></PropertyGroup></Project>",
    )
    repo.write("src/App/App.csproj", "<Project/>")
    result = run(repo.root, concern="stack", env=repo.env)
    red = [r for r in result.rows if r.verdict in {Verdict.FAILING, Verdict.NOT_SET_UP} and r.id != "stack.tool-pins"]
    assert red
    assert all(r.fixed_by is FixedBy.OWNER and r.evidence.startswith("unproven-standard: ") for r in red)
    data = json.loads(report.as_json(result))
    row = next(r for r in data["rows"] if r["id"] == "stack.dotnet.formatter")
    assert row["fixed_by"] == "owner"
    assert row["evidence"].startswith("unproven-standard: ")
    assert row["remediation"].startswith("unproven-standard: ")
    line = next(line for line in report.markdown(result).splitlines() if "| ⚠️ | `stack.dotnet.formatter`" in line)
    assert line.rstrip().endswith("| owner |")


def test_the_brief_form_lists_only_what_is_not_passing(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    out = report.gate(run(repo.root, env=repo.env))
    assert "gate.one-command -- not set up" in out
    assert out.strip().splitlines()[-1].startswith("blueprint: ")


def test_the_summary_without_audit_says_it_omits_audit_rows_and_matches_the_readme_with_it(
    repo: Repo, scratch_concern: None, capsys: pytest.CaptureFixture[str]
) -> None:
    @check("scratch.slow", "needs this clone's state", audit_only=True)
    def _slow(_ctx: object) -> Finding:
        return failing("red only under audit", "fix it")

    root = str(repo.root)
    main(["--repo", root, "--concern", "scratch", "--audit", "--write"])
    capsys.readouterr()
    readme = (repo.root / ".config/blueprint/reports/README.md").read_text()

    audited = report.summary(run_audit(repo.root, concern="scratch", env=repo.env))
    assert audited.strip() in readme
    assert "| scratch | 0 | 1 |" in audited

    bare = report.summary(run(repo.root, concern="scratch", env=repo.env))
    assert "| scratch |" not in bare
    assert "audit-only checkpoints not run: 1" in bare
    assert "--audit" in bare
    assert "not run" not in audited


def _red_override(repo: Repo, fields: str) -> None:
    repo.write(".config/blueprint.toml", f'[[override]]\nid = "scratch.red"\ncode = "not-applicable"\n{fields}\n')


@pytest.fixture
def red_check(scratch_concern: None) -> None:
    @check("scratch.red", "always red")
    def _red(_ctx: object) -> Finding:
        return failing("red", "nothing")


def test_an_override_citing_a_decision_record_needs_no_expiry(repo: Repo, red_check: None) -> None:
    _red_override(repo, 'reason = "no CI by decision"\nadr = "0003"')
    result = run(repo.root, concern="scratch", env=repo.env, today=date(2099, 1, 1))
    assert result.rows[0].verdict is Verdict.PASSING
    assert "ADR 0003" in result.rows[0].evidence
    assert result.problems == ()


@pytest.mark.parametrize(
    ("fields", "named"),
    [('reason = "r"', "expires"), ('reason = "  "\nexpires = 2099-01-01', "reason")],
)
def test_an_unjustified_override_is_a_reported_problem_and_does_not_count(repo: Repo, red_check: None, fields: str, named: str) -> None:
    _red_override(repo, fields)
    result = run(repo.root, concern="scratch", env=repo.env)
    assert result.rows[0].verdict is Verdict.FAILING
    assert any(named in p for p in result.problems), result.problems
    assert result.exit_code == 1


def _ignore(repo: Repo, fields: str) -> None:
    repo.write(".config/blueprint.toml", f'[[profile.ignore]]\npath = "prototype"\n{fields}\n')
    repo.write("prototype/spike/Spike.csproj", "<Project/>")


def test_a_declared_throwaway_dir_does_not_set_the_stack(repo: Repo) -> None:
    _ignore(repo, 'reason = "throwaway spikes bind nothing"\nexpires = 2099-01-01')
    result = run(repo.root, env=repo.env)
    assert result.profile.stacks == ()
    assert result.problems == ()


def test_the_same_dir_without_the_ignore_sets_dotnet_and_names_the_file(repo: Repo) -> None:
    repo.write("prototype/spike/Spike.csproj", "<Project/>")
    profile = run(repo.root, env=repo.env).profile
    assert profile.stacks == ("dotnet",)
    assert dict(profile.stack_files)["dotnet"] == "prototype/spike/Spike.csproj"


@pytest.mark.parametrize(
    ("fields", "named"),
    [("expires = 2099-01-01", "reason"), ('reason = "r"', "expires")],
)
def test_an_unjustified_ignore_is_a_problem_and_ignores_nothing(repo: Repo, fields: str, named: str) -> None:
    _ignore(repo, fields)
    result = run(repo.root, env=repo.env)
    assert result.profile.stacks == ("dotnet",)
    assert any("ignore" in p and named in p for p in result.problems), result.problems


def test_an_override_needs_no_code_and_a_missing_decided_by_reads_unknown(repo: Repo, red_check: None) -> None:
    repo.write(".config/blueprint.toml", '[[override]]\nid = "scratch.red"\nreason = "r"\nexpires = 2099-01-01\n')
    result = run(repo.root, concern="scratch", env=repo.env)
    assert result.rows[0].verdict is Verdict.PASSING
    assert result.problems == ()
    assert [(o.id, o.decided_by) for o in result.overrides] == [("scratch.red", "unknown")]


def test_a_scoped_override_leaves_the_row_to_its_check(repo: Repo, red_check: None) -> None:
    repo.write(".config/blueprint.toml", '[[override]]\nid = "scratch.red"\nscope = "src/x.py"\nreason = "r"\nexpires = 2099-01-01\n')
    assert run(repo.root, concern="scratch", env=repo.env).rows[0].verdict is Verdict.FAILING


@pytest.mark.parametrize(
    ("fields", "named"), [("expires = 2099-01-01", "reason"), ('reason = " "\nexpires = 2099-01-01', "reason"), ('reason = "r"', "expires")]
)
def test_a_scoped_override_is_justified_like_any_other(repo: Repo, red_check: None, fields: str, named: str) -> None:
    repo.write(".config/blueprint.toml", f'[[override]]\nid = "scratch.red"\nscope = "src/x.py"\n{fields}\n')
    result = run(repo.root, concern="scratch", env=repo.env)
    assert any(named in p for p in result.problems), result.problems
    assert result.exit_code == 1


def test_an_unknown_decided_by_is_a_problem(repo: Repo, red_check: None) -> None:
    repo.write(".config/blueprint.toml", '[[override]]\nid = "scratch.red"\nreason = "r"\nexpires = 2099-01-01\ndecided_by = "bot"\n')
    assert any("decided_by" in p for p in run(repo.root, concern="scratch", env=repo.env).problems)


def _detection(repo: Repo, fields: str) -> None:
    repo.write(".config/blueprint.toml", f'[[override]]\nid = "detection"\nscope = "prototype"\n{fields}\n')
    repo.write("prototype/spike/Spike.csproj", "<Project/>")


def test_a_detection_override_skips_its_path(repo: Repo) -> None:
    _detection(repo, 'reason = "throwaway spikes bind nothing"\nexpires = 2099-01-01')
    result = run(repo.root, env=repo.env)
    assert result.profile.stacks == ()
    assert result.problems == ()
    assert any("prototype" in n and "throwaway spikes bind nothing" in n for n in result.notices)


def test_declared_stacks_report_which_detection_they_replace(repo: Repo) -> None:
    repo.write("app/App.csproj", "<Project/>")
    repo.write(".config/blueprint.toml", '[profile]\nstacks = ["python-uv"]\n')
    result = run(repo.root, concern="scratch", env=repo.env)
    assert result.profile.stacks == ("python-uv",)
    assert any("declared" in n and "python-uv" in n and "dotnet" in n and "App.csproj" in n for n in result.notices)


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ('kind = "library"', ("kind", "library", "application")),
        ('frameworks = {vite = "ui"}', ("vite", "ui", "web")),
    ],
)
def test_declared_profile_values_explain_the_detection_they_replace(repo: Repo, fields: str, expected: tuple[str, ...]) -> None:
    repo.write("web/vite.config.ts", "export default {}")
    repo.write(".config/blueprint.toml", f"[profile]\n{fields}\n")
    result = run(repo.root, concern="scratch", env=repo.env)
    assert any("declared" in notice and all(part in notice for part in expected) for notice in result.notices)


@pytest.mark.parametrize(("fields", "named"), [("expires = 2099-01-01", "reason"), ('reason = "r"', "expires")])
def test_an_unjustified_detection_override_skips_nothing(repo: Repo, fields: str, named: str) -> None:
    _detection(repo, fields)
    result = run(repo.root, env=repo.env)
    assert result.profile.stacks == ("dotnet",)
    assert any(named in p for p in result.problems), result.problems


def test_a_detection_override_naming_one_file_keeps_that_file_out_of_the_stack(repo: Repo) -> None:
    for name in ("tools/a.sh", "scripts/b.sh"):
        repo.write_executable(name, "#!/usr/bin/env bash\nset -euo pipefail\n" + "echo x\n" * 12)
    repo.write(
        ".config/blueprint.toml",
        '[[profile.ignore]]\npath = "tools/a.sh"\nreason = "r"\nexpires = 2099-01-01\n'
        '[[override]]\nid = "detection"\nscope = "scripts/b.sh"\nreason = "r"\nexpires = 2099-01-01\n',
    )
    result = run(repo.root, env=repo.env)
    assert "shell" not in result.profile.stacks
    assert result.problems == ()
    assert any("detection skips 'scripts/b.sh': r" in notice for notice in result.notices)
    assert any(
        "blueprint exception add override detection --reason r --scope tools/a.sh --expires 2099-01-01" in notice
        for notice in result.notices
    )


def test_a_detection_override_needs_a_scope(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", '[[override]]\nid = "detection"\nreason = "r"\nexpires = 2099-01-01\n')
    assert any("scope" in p for p in run(repo.root, env=repo.env).problems)


def test_an_old_ignore_still_works_and_is_reported_with_its_replacement(repo: Repo) -> None:
    _ignore(repo, 'reason = "throwaway spikes bind nothing"\nexpires = 2099-01-01')
    result = run(repo.root, env=repo.env)
    assert result.profile.stacks == ()
    assert result.problems == ()
    (notice,) = result.notices
    assert "[[profile.ignore]]" in notice
    assert "move it to an [[override]] in .config/blueprint.toml" in notice
    command = "blueprint exception add override detection --reason 'throwaway spikes bind nothing' --scope prototype --expires 2099-01-01"
    assert command in notice
    text = report.markdown(result)
    assert "[[profile.ignore]]" in text
    assert f"```sh\n{command}\n```" in text
    assert notice in json.loads(report.as_json(result))["notices"]


def _two_overrides(repo: Repo) -> None:
    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "scratch.red"\nreason = "no CI by design"\ndecided_by = "owner"\nadr = "0003"\n\n'
        '[[override]]\nid = "stack.shell.strict-mode"\nscope = "tools/probe.sh"\nreason = "a probe"\nexpires = 2099-01-01\n',
    )


def test_the_markdown_report_lists_every_override_before_the_facts(repo: Repo, red_check: None) -> None:
    _two_overrides(repo)
    text = report.markdown(run(repo.root, concern="scratch", env=repo.env))
    assert text.index("## Overrides") < text.index("## Facts and evidence")
    assert text.index("engine:") < text.index("## Overrides")
    block = text[text.index("## Overrides") : text.index("## Facts and evidence")]
    assert "`scratch.red`" in block
    assert "owner" in block
    assert "ADR 0003" in block
    assert "`stack.shell.strict-mode`" in block
    assert "tools/probe.sh" in block
    assert "unknown" in block
    assert "until 2099-01-01" in block
    assert "a probe" in block


def test_the_json_report_lists_the_same_overrides(repo: Repo, red_check: None) -> None:
    _two_overrides(repo)
    data = json.loads(report.as_json(run(repo.root, concern="scratch", env=repo.env)))
    assert data["overrides"] == [
        {
            "id": "scratch.red",
            "scope": "",
            "reason": "no CI by design",
            "decided_by": "owner",
            "expires": None,
            "adr": "0003",
            "problem": None,
        },
        {
            "id": "stack.shell.strict-mode",
            "scope": "tools/probe.sh",
            "reason": "a probe",
            "decided_by": "unknown",
            "expires": "2099-01-01",
            "adr": "",
            "problem": None,
        },
    ]


def test_the_summary_cuts_a_long_first_to_fix_at_a_word_and_marks_the_cut() -> None:
    text = "flake.lock committed beside every flake.nix (pins nixpkgs and every input); the Nix that runs the gate is pinned"
    cut = clip(text, 90)
    assert len(cut) <= 90
    assert cut.endswith("…")
    assert text.startswith(cut.removesuffix("…").rstrip())
    assert text[len(cut.removesuffix("…").rstrip())] == " "
    assert clip("short", 90) == "short"


def test_a_hooks_git_variables_never_reach_the_repo_they_name(repo: Repo, tmp_path: Path) -> None:
    victim = tmp_path / "victim"
    git = ["git", "-c", "user.email=t@invalid", "-c", "user.name=t"]
    subprocess.run(["git", "init", "-q", str(victim)], check=True)
    subprocess.run([*git, "-C", str(victim), "commit", "-q", "--allow-empty", "-m", "root"], check=True)
    subprocess.run(["git", "-C", str(victim), "worktree", "add", "-q", str(tmp_path / "wt")], check=True)
    before = (victim / ".git/config").read_text()
    repo.write(".gitignore", ".worktrees/\n")
    repo.commit()
    leaked = {**repo.env, "GIT_DIR": str(victim / ".git/worktrees/wt"), "GIT_WORK_TREE": str(tmp_path / "wt")}
    run(repo.root, env=leaked)
    assert (victim / ".git/config").read_text() == before


def test_write_leaves_git_status_clean(repo: Repo) -> None:
    repo.write("README.md", "x\n")
    repo.commit()
    report.write(run(repo.root, env=repo.env), repo.root, date(2026, 10, 10))
    assert (repo.root / ".config/blueprint/reports/README.md").is_file()
    assert repo.git("status", "--porcelain", "--untracked-files=all").splitlines() == []
