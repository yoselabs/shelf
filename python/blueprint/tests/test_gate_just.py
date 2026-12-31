from __future__ import annotations

import re
import shlex
import shutil
import tomllib
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Context, Finding, Profile, Verdict
from blueprint.profile import load_state
from blueprint.runner import judge_row, run
from blueprint.testing import run_exception_cli

from blueprint import apply as row_fixes
from blueprint import floor_adoption, gate_graph, render

if TYPE_CHECKING:
    from blueprint.testing import Repo


def _row(repo: Repo, check_id: str, *, audit: bool = True) -> tuple[Verdict, str]:
    if audit:
        found = judge_row(
            check_id, Context(repo.root, Profile("library", (), (), (), None), env=repo.env, settings=load_state(repo.root).settings)
        ).finding
        return found.verdict, found.evidence
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    return rows[check_id].verdict, rows[check_id].evidence


def test_one_command_passes_when_just_dry_run_resolves(repo: Repo) -> None:
    repo.write("justfile", "check: lint\nlint:\n    true\n")
    verdict, evidence = _row(repo, "gate.one-command")
    assert verdict is Verdict.PASSING
    assert "just --dry-run check" in evidence


def test_gate_graph_needs_no_release_recipe(repo: Repo) -> None:
    repo.write("justfile", "check: test\ntest:\n    uv run blueprint gate test\nunused:\n    uv run blueprint gate test-all\n")
    gate = gate_graph.load(Context(repo.root, Profile("library", (), (), (), None), env=repo.env))
    assert gate is not None
    assert not gate.has_recipe("check-all")
    assert "blueprint gate test" in gate.gate_recipes()
    assert "test-all" not in gate.gate_recipes()


def test_the_justfile_is_dumped_once_per_run_however_many_checks_ask(repo: Repo) -> None:
    repo.write("justfile", "check:\n    true\n")
    counter = repo.bin_dir / "dumps"
    real = shutil.which("just", path=repo.env["PATH"])
    assert real is not None
    (repo.bin_dir / "just").write_text(f'#!/bin/sh\necho x >> "{counter}"\nexec "{real}" "$@"\n')
    (repo.bin_dir / "just").chmod(0o755)
    ctx = Context(repo.root, Profile("library", (), (), (), None), env=repo.env)
    first, second = gate_graph.load(ctx), gate_graph.load(ctx)
    assert first is second
    assert counter.read_text().count("x") == 1


def test_one_command_fails_when_check_names_a_missing_recipe(repo: Repo) -> None:
    repo.write("justfile", "check: lint preset\nlint:\n    true\n")
    verdict, evidence = _row(repo, "gate.one-command")
    assert verdict is Verdict.FAILING
    assert "preset" in evidence


def test_one_command_is_not_set_up_when_the_justfile_has_no_check(repo: Repo) -> None:
    repo.write("justfile", "lint:\n    true\n")
    assert _row(repo, "gate.one-command")[0] is Verdict.NOT_SET_UP


def test_the_dry_run_executes_nothing(repo: Repo) -> None:
    repo.write("justfile", "check:\n    touch ran.txt\n")
    _row(repo, "gate.one-command")
    assert not (repo.root / "ran.txt").exists()


@pytest.mark.parametrize("value", ["-p no:cov --maxfail=1"])
def test_recipe_calls_preserves_quoted_flag_values(repo: Repo, value: str) -> None:
    repo.write("justfile", f'check:\n    uv run blueprint gate test --pytest-args "{value}"\n')
    assert _row(repo, "gate.recipe-calls", audit=False)[0] is Verdict.PASSING


def test_recipe_calls_checks_continued_lines(repo: Repo) -> None:
    repo.write("justfile", "check:\n    uv run blueprint gate test \\\n        --bogus\n")
    verdict, evidence = _row(repo, "gate.recipe-calls", audit=False)
    assert verdict is Verdict.FAILING
    assert "--bogus" in evidence


def test_a_justfile_passes_the_runner_row(repo: Repo) -> None:
    repo.write("justfile", "check:\n    true\n")
    assert _row(repo, "gate.runner")[0] is Verdict.PASSING


def test_a_makefile_only_repo_fails_the_runner_row_and_the_remediation_names_the_migration(repo: Repo) -> None:
    repo.write("Makefile", "check:\n\ttrue\n")
    verdict, evidence = _row(repo, "gate.runner")
    assert verdict is Verdict.FAILING
    assert "Makefile" in evidence
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    assert "justfile" in rows["gate.runner"].remediation
    assert "ADR 0023" in rows["gate.runner"].remediation


def test_a_makefile_is_not_read_as_a_gate(repo: Repo) -> None:
    repo.write("Makefile", "check: lint\nlint:\n\ttrue\n")
    assert _row(repo, "gate.one-command")[0] is Verdict.NOT_SET_UP


def test_the_runner_row_does_not_apply_without_gate_runner(repo: Repo) -> None:
    assert _row(repo, "gate.runner")[0] is Verdict.NOT_APPLICABLE


_JUSTFILE_BLUEPRINT = """check: (gate "check-host")

[private]
gate target:
    #!/usr/bin/env bash
    just {{ target }}

check-host: blueprint

blueprint:
    python3 -m blueprint check --repo . --brief
"""


def test_runs_blueprint_follows_an_argument_edge(repo: Repo) -> None:
    repo.write("justfile", _JUSTFILE_BLUEPRINT)
    assert _row(repo, "gate.runs-blueprint")[0] is Verdict.PASSING


def test_runs_blueprint_fails_when_no_recipe_the_gate_reaches_runs_it(repo: Repo) -> None:
    repo.write("justfile", _JUSTFILE_BLUEPRINT.replace("check-host: blueprint", "check-host:\n    true"))
    assert _row(repo, "gate.runs-blueprint")[0] is Verdict.NOT_SET_UP


def test_guard_scripts_are_found_through_dependencies_and_resolved_variables(repo: Repo) -> None:
    repo.write(
        "justfile",
        'guard_py := "tools/no-secrets.py"\ncheck: guard\nguard:\n    python3 {{ guard_py }}\nother:\n    python3 tools/unreached.py\n',
    )
    repo.write("tools/no-secrets.py", "")
    repo.write("tools/unreached.py", "")
    verdict, evidence = _row(repo, "gate.guards-have-red-tests")
    assert verdict is Verdict.FAILING
    assert "tools/no-secrets.py" in evidence
    assert "unreached" not in evidence
    repo.write("tests/test_no_secrets.py", "# plants a secret, runs no_secrets\n")
    assert _row(repo, "gate.guards-have-red-tests")[0] is Verdict.PASSING


def test_a_checker_script_nothing_runs_fails_and_one_the_gate_reaches_passes(repo: Repo) -> None:
    repo.write("justfile", "check: lint\nlint:\n    python3 tools/check_names.py\n")
    repo.write("tools/check_names.py", "")
    repo.write("tools/check_orphan.py", "")
    verdict, evidence = _row(repo, "gate.checkers-wired")
    assert verdict is Verdict.FAILING
    assert "check_orphan.py" in evidence
    assert "check_names.py" not in evidence


def test_clean_clone_runs_just_check(repo: Repo) -> None:
    repo.write("justfile", "check:\n    test -f committed.txt\n")
    repo.write("committed.txt", "x")
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    assert _row(repo, "gate.clean-clone")[0] is Verdict.PASSING
    repo.write("justfile", "check:\n    test -f uncommitted.txt\n")
    repo.commit()
    verdict, evidence = _row(repo, "gate.clean-clone")
    assert verdict is Verdict.FAILING
    assert "`just check`" in evidence


def test_a_justfile_without_just_installed_is_not_checked_not_failed(repo: Repo) -> None:
    repo.write("justfile", "check:\n    true\n")
    repo.env["PATH"] = str(repo.bin_dir)
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    assert rows["gate.one-command"].verdict is Verdict.NOT_CHECKED


def test_the_pinned_just_in_the_repos_venv_is_used_when_none_is_on_path(repo: Repo) -> None:
    repo.write("justfile", "check:\n    true\n")
    repo.write_executable(".venv/bin/just", "#!/bin/sh\nexit 0\n")
    repo.env["PATH"] = str(repo.bin_dir)
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    assert rows["gate.one-command"].verdict is Verdict.PASSING


_STEPS = 'check: (steps "lint" "test")\nsteps +names:\n    true\nlint:\n    true\ntest:\n    true\n'


def test_step_inputs_fails_with_no_declaration_file(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    verdict, evidence = _row(repo, "gate.step-inputs")
    assert verdict is Verdict.FAILING
    assert "lint, test" in evidence


def test_step_inputs_passes_when_every_step_declares(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    repo.write("gate-inputs.toml", 'lint = ["*.py"]\ntest = ["*"]\n')
    assert _row(repo, "gate.step-inputs")[0] is Verdict.PASSING


def test_step_inputs_is_not_applicable_when_the_gate_runs_no_steps(repo: Repo) -> None:
    repo.write("justfile", "check: lint\nlint:\n    true\n")
    assert _row(repo, "gate.step-inputs")[0] is Verdict.NOT_APPLICABLE


@pytest.mark.parametrize("file", ["gate-inputs.toml", ".config/gate-inputs.toml"])
def test_orphan_input_declarations_name_the_missing_step_and_likely_replacement(repo: Repo, file: str) -> None:
    repo.write("justfile", _STEPS)
    repo.write(file, 'lint = ["*.py"]\ntest = ["*"]\ntset = []\n')
    verdict, evidence = _row(repo, "gate.input-names")
    assert verdict is Verdict.FAILING
    assert file in evidence
    assert "tset" in evidence
    assert "test" in evidence


def test_apply_freezes_existing_orphans_once_and_refuses_new_names(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    repo.write(".config/gate-inputs.toml", 'tset = ["contract/*"]\n')
    assert row_fixes.apply(repo.root, "gate.input-names", yes=True, env=repo.env).applied
    assert _row(repo, "gate.input-names")[0] is Verdict.PASSING
    repo.write(".config/gate-inputs.toml", 'tset = ["contract/*"]\nother = ["contract/*"]\n')
    assert _row(repo, "gate.input-names")[0] is Verdict.FAILING
    assert not row_fixes.apply(repo.root, "gate.input-names", yes=True, env=repo.env).applied


@pytest.mark.parametrize("collision", [False, True])
def test_apply_repairs_blueprint_node_renames_instead_of_freezing_them(repo: Repo, *, collision: bool) -> None:
    repo.write("frontend/package.json", '{"devDependencies":{"vitest":"1"}}')
    repo.write("frontend/pnpm-lock.yaml", "")
    repo.declare_module("frontend")
    assert ".config/blueprint/step-inputs.toml" in render.write(repo.root)
    before = '# contract inputs\n"ui-test" = [\n  "contract/*",\n]\n'
    if collision:
        before += '"frontend::test" = ["schema/*"]\n'
    repo.write(".config/gate-inputs.toml", before)
    verdict, evidence = _row(repo, "gate.input-names")
    assert verdict is Verdict.FAILING
    assert "frontend::test" in evidence
    assert row_fixes.apply(repo.root, "gate.input-names", yes=True, env=repo.env).applied
    inputs = tomllib.loads((repo.root / ".config/gate-inputs.toml").read_text())
    assert "ui-test" not in inputs
    assert set(inputs["frontend::test"]) == ({"contract/*", "schema/*"} if collision else {"contract/*"})
    assert _row(repo, "gate.input-names")[0] is Verdict.PASSING


@pytest.mark.parametrize("existing", [False, True])
def test_adoption_records_input_orphans_even_when_empty_and_never_accepts_a_later_orphan(repo: Repo, *, existing: bool) -> None:
    repo.write("justfile", _STEPS)
    if existing:
        repo.write(".config/gate-inputs.toml", 'tset = ["contract/*"]\n')
    floor_adoption.freeze_sizes(repo.root, repo.env)
    assert _row(repo, "gate.input-names")[0] is Verdict.PASSING
    repo.write(".config/gate-inputs.toml", 'tset = ["contract/*"]\nother = []\n')
    floor_adoption.freeze_sizes(repo.root, repo.env)
    verdict, evidence = _row(repo, "gate.input-names")
    assert verdict is Verdict.FAILING
    assert "other" in evidence


def test_a_step_run_on_any_change_without_a_reason_fails_and_is_named(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    repo.write("gate-inputs.toml", 'lint = ["*.py"]\ntest = ["*"]\n')
    verdict, evidence = _row(repo, "gate.wide-inputs-have-a-reason")
    assert verdict is Verdict.FAILING
    assert "test" in evidence
    assert "lint" not in evidence


def test_a_wide_step_passes_with_a_reason_of_a_known_kind(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    repo.write("gate-inputs.toml", 'lint = ["*.py"]\ntest = ["*"]\n[wide]\ntest = "self-keyed: units hash what each reaches"\n')
    assert _row(repo, "gate.wide-inputs-have-a-reason")[0] is Verdict.PASSING


@pytest.mark.parametrize("reason", ["self-keyed:", "reads everything: yes"])
def test_a_wide_reason_must_start_with_a_known_kind_and_say_something(repo: Repo, reason: str) -> None:
    repo.write("justfile", _STEPS)
    repo.write("gate-inputs.toml", f'lint = ["*.py"]\ntest = ["*"]\n[wide]\ntest = "{reason}"\n')
    assert _row(repo, "gate.wide-inputs-have-a-reason")[0] is Verdict.FAILING


def test_a_wide_entry_for_a_step_that_is_no_longer_wide_is_stale(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    repo.write("gate-inputs.toml", 'lint = ["*.py"]\ntest = ["*.py"]\n[wide]\ntest = "self-keyed: units"\n')
    verdict, evidence = _row(repo, "gate.wide-inputs-have-a-reason")
    assert verdict is Verdict.FAILING
    assert "test" in evidence


def test_the_wide_row_is_not_applicable_with_no_declarations(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    assert _row(repo, "gate.wide-inputs-have-a-reason")[0] is Verdict.NOT_APPLICABLE


_DEFAULTS = 'lint = ["*.py"]\ntest = ["*"]\n[wide]\ntest = "self-keyed: units"\n'
_MINE = 'check: (steps "lint" "test" "mine")\nsteps +names:\n    true\nlint:\n    true\ntest:\n    true\nmine:\n    true\n'


def test_a_repo_with_no_declaration_file_passes_on_the_rendered_defaults(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    repo.write(".config/blueprint/step-inputs.toml", _DEFAULTS)
    assert _row(repo, "gate.step-inputs")[0] is Verdict.PASSING


def test_a_step_with_no_default_and_no_declaration_fails_and_is_named(repo: Repo) -> None:
    repo.write("justfile", _MINE)
    repo.write(".config/blueprint/step-inputs.toml", _DEFAULTS)
    verdict, evidence = _row(repo, "gate.step-inputs")
    assert verdict is Verdict.FAILING
    assert evidence.startswith("mine:")


def test_the_defaults_wide_steps_need_no_reason_from_the_repo(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    repo.write(".config/blueprint/step-inputs.toml", _DEFAULTS)
    assert _row(repo, "gate.wide-inputs-have-a-reason")[0] is Verdict.NOT_APPLICABLE


def test_a_widening_list_needs_no_reason(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    repo.write(".config/blueprint/step-inputs.toml", _DEFAULTS)
    repo.write("gate-inputs.toml", 'lint = ["*.cfg"]\n')
    assert _row(repo, "gate.narrowed-inputs-have-a-reason")[0] is Verdict.NOT_APPLICABLE
    assert _row(repo, "gate.step-inputs")[0] is Verdict.PASSING


def test_narrowing_with_only_a_reason_fails(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    repo.write(".config/blueprint/step-inputs.toml", _DEFAULTS)
    repo.write("gate-inputs.toml", 'lint = ["src/*.py"]\n[narrow]\nlint = "only src is linted; scripts are shellchecked elsewhere"\n')
    assert _row(repo, "gate.narrowed-inputs-have-a-reason")[0] is Verdict.FAILING


@pytest.mark.parametrize("reason", [""])
def test_narrowing_without_a_reason_fails(repo: Repo, reason: str) -> None:
    repo.write("justfile", _STEPS)
    repo.write(".config/blueprint/step-inputs.toml", _DEFAULTS)
    repo.write("gate-inputs.toml", f'lint = ["src/*.py"]\n[narrow]\nlint = "{reason}"\n')
    verdict, evidence = _row(repo, "gate.narrowed-inputs-have-a-reason")
    assert verdict is Verdict.FAILING
    assert "lint" in evidence


def test_a_narrow_entry_with_no_list_or_no_default_fails(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    repo.write(".config/blueprint/step-inputs.toml", _DEFAULTS)
    repo.write("gate-inputs.toml", 'mine = ["*.x"]\n[narrow]\nlint = "a long enough reason here"\nmine = "a long enough reason here"\n')
    verdict, evidence = _row(repo, "gate.narrowed-inputs-have-a-reason")
    assert verdict is Verdict.FAILING
    assert "no `lint = [...]` list" in evidence
    assert "no default to narrow" in evidence


@pytest.mark.parametrize("why", ["todo todo todo"])
def test_a_wide_reason_that_is_a_placeholder_fails(repo: Repo, why: str) -> None:
    repo.write("justfile", _STEPS)
    repo.write("gate-inputs.toml", f'lint = ["*.py"]\ntest = ["*"]\n[wide]\ntest = "self-keyed: {why}"\n')
    assert _row(repo, "gate.wide-inputs-have-a-reason")[0] is Verdict.FAILING


@pytest.mark.parametrize("why", ["xxxxxxxxxxxxxxxx", "to be decided later"])
def test_a_narrow_reason_that_is_a_placeholder_fails(repo: Repo, why: str) -> None:
    repo.write("justfile", _STEPS)
    repo.write(".config/blueprint/step-inputs.toml", _DEFAULTS)
    repo.write("gate-inputs.toml", f'lint = ["src/*.py"]\n[narrow]\nlint = "{why}"\n')
    assert _row(repo, "gate.narrowed-inputs-have-a-reason")[0] is Verdict.FAILING


def test_dot_config_wins_and_the_message_names_the_file_read(repo: Repo) -> None:
    repo.write("justfile", _STEPS)
    repo.write("gate-inputs.toml", 'lint = ["*.py"]\ntest = ["*"]\n')
    repo.write(".config/gate-inputs.toml", 'lint = ["*.py"]\n')
    verdict, evidence = _row(repo, "gate.step-inputs")
    assert verdict is Verdict.FAILING
    assert ".config/gate-inputs.toml" in evidence


_NARROW_TODAY = date(2026, 12, 28)
_NARROW_LIST = 'lint = ["src/*.py"]\n[narrow]\nlint = "only src is linted; scripts are shellchecked elsewhere"\n'


def _narrow_finding(repo: Repo, today: date = _NARROW_TODAY) -> Finding:
    return judge_row(
        "gate.narrowed-inputs-have-a-reason",
        Context(repo.root, Profile("library", (), (), (), None), env=repo.env, today=today),
    ).finding


@pytest.mark.parametrize("file", ["gate-inputs.toml", ".config/gate-inputs.toml"])
@pytest.mark.parametrize(
    "change",
    [
        "none",
        "permanent",
        "on-expiry",
        "pending",
        "list",
        "defaults",
        "step",
        "file",
        "reason",
        "expired",
        "expiry-edited",
        "invalid-until",
        "unsigned",
        "future",
        "token",
        "count",
        "words",
    ],
)
def test_narrowing_requires_the_recorded_yes_for_its_exact_claim(repo: Repo, file: str, change: str) -> None:
    repo.write("justfile", _STEPS)
    repo.write(".config/blueprint/step-inputs.toml", _DEFAULTS)
    repo.write(file, _NARROW_LIST)
    finding = _narrow_finding(repo)
    assert finding.verdict is Verdict.FAILING
    commands = re.findall(r"`(blueprint exception add approval [^`]+)`", finding.remediation)
    assert len(commands) == 1, finding.remediation
    expiry = [] if change == "permanent" else ["--until", "2026-12-29"]
    added = run_exception_cli(repo.root, [*shlex.split(commands[0])[2:], *expiry], _NARROW_TODAY)
    assert added.returncode == 0, added.stderr
    identifier = re.search(r"\b[0-9a-f]{12}\b", added.stdout)
    assert identifier is not None, added.stdout
    assert _narrow_finding(repo).verdict is Verdict.FAILING
    if change != "pending":
        yes = run_exception_cli(repo.root, ["yes", identifier.group(), "--said", "Yes, allow exactly these lint inputs"], _NARROW_TODAY)
        assert yes.returncode == 0, yes.stderr
    if change in {"list", "step", "reason"}:
        before, after = {
            "list": ("src/*.py", "src/only.py"),
            "step": ("lint", "test"),
            "reason": ("only src", "only source"),
        }[change]
        repo.write(file, _NARROW_LIST.replace(before, after))
    if change == "defaults":
        repo.write(".config/blueprint/step-inputs.toml", _DEFAULTS.replace("*.py", "*"))
    if change == "file":
        other = ".config/gate-inputs.toml" if file == "gate-inputs.toml" else "gate-inputs.toml"
        (repo.root / file).unlink()
        repo.write(other, _NARROW_LIST)
    if change in {"expiry-edited", "invalid-until", "unsigned", "future", "token", "count", "words"}:
        state = (repo.root / ".config/blueprint.toml").read_text()
        before, after = {
            "expiry-edited": ("2026-12-29", "2027-01-01"),
            "invalid-until": ("until = 2026-12-29", 'until = "never"'),
            "unsigned": ('decided_by = "owner"', 'decided_by = "agent"'),
            "future": ("confirmed_on = 2026-12-28", "confirmed_on = 2027-01-01"),
            "token": ("approved_claim =", "old_claim ="),
            "count": ("count = 1", "count = 2"),
            "words": ("said =", "old_said ="),
        }[change]
        repo.write(".config/blueprint.toml", state.replace(before, after))
    today = {"expired": date(2026, 12, 30), "on-expiry": date(2026, 12, 29)}.get(change, _NARROW_TODAY)
    expected = Verdict.PASSING if change in {"none", "permanent", "on-expiry"} else Verdict.FAILING
    assert _narrow_finding(repo, today).verdict is expected


def test_gate_graph_reads_the_recipes_of_a_just_module(repo: Repo) -> None:
    repo.write("justfile", "mod ui\ncheck: ui::lint\n")
    repo.write("ui/mod.just", "lint: prepare\n    uv run blueprint gate lint\nprepare:\n    true\n")
    gate = gate_graph.load(Context(repo.root, Profile("library", (), (), (), None), env=repo.env))
    assert gate is not None
    assert {"check", "ui::lint", "ui::prepare"} <= gate.recipes.keys()
    assert gate.recipes["ui::lint"].names == ("ui::prepare",)
    assert "blueprint gate lint" in gate.gate_recipes()
    assert gate.has_recipe("ui::lint")
