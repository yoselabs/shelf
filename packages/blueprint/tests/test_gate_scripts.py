"""The script rows: `gate.guards-have-red-tests`, `gate.checkers-wired` and `gate.superseded-scripts`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.init import RECIPES
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo
from packages.blueprint.tests.gate_support import verdict_of


def _hook_config_shaped(repo: Repo) -> None:
    """`make check` runs no script itself: it runs pre-commit, whose local hooks run the repo's guards."""
    repo.write("justfile", "check: lint\nlint:\n\tuvx pre-commit run --all-files\n")
    repo.write(".pre-commit-config.yaml", _HOOK_CONFIG)
    repo.write("tools/doctor.py", "")
    repo.write("tools/check-lock-age.py", "")
    repo.write("tools/tests/test_doctor.py", "# plants a violation and runs tools/doctor.py\n")


_HOOK_CONFIG = """repos:
  - repo: local
    hooks:
      - id: doctor
        entry: uv run tools/doctor.py
        language: system
      - id: lock-age
        entry: uv run tools/check-lock-age.py
        language: system
      - id: repo-tests
        entry: bash -c 'for t in tools/tests/test_*.py; do uv run "$t"; done'
        language: system
"""


# a consumer, 2026-10-12: `python3 -I tools/check_dockerfile_pins.py` was not seen as a gate script at all.
def _pins_recipe() -> str:
    return (RECIPES / "check_dockerfile_pins.py").read_text()


def test_guard_scripts_pass_when_a_test_names_each(repo: Repo) -> None:
    repo.write("justfile", "check: guard\nguard:\n\tpython3 tools/no-secrets.py\n")
    repo.write("tools/no-secrets.py", "")
    repo.write("tests/test_no_secrets.py", "# runs tools/no_secrets against a planted secret\n")
    assert verdict_of(repo, "gate.guards-have-red-tests")[0] is Verdict.PASSING


def test_guard_scripts_fail_when_one_has_no_test(repo: Repo) -> None:
    repo.write(
        "justfile", "check: guard\nguard:\n\t@g=tools/no-secrets.py; python3 $$g\nother:\n\tpython3 tools/untested-but-unreached.py\n"
    )
    repo.write("tools/no-secrets.py", "")
    repo.write("tools/untested-but-unreached.py", "")
    verdict, evidence = verdict_of(repo, "gate.guards-have-red-tests")
    assert verdict is Verdict.FAILING
    assert "tools/no-secrets.py" in evidence
    assert "unreached" not in evidence


def test_guard_scripts_do_not_apply_when_check_runs_none(repo: Repo) -> None:
    repo.write("justfile", "check:\n\ttrue\n")
    assert verdict_of(repo, "gate.guards-have-red-tests")[0] is Verdict.NOT_APPLICABLE


def test_guards_run_through_pre_commit_hooks_are_judged_for_a_naming_test(repo: Repo) -> None:
    _hook_config_shaped(repo)
    verdict, evidence = verdict_of(repo, "gate.guards-have-red-tests")
    assert verdict is Verdict.FAILING
    assert "tools/check-lock-age.py" in evidence
    assert "tools/doctor.py" not in evidence
    repo.write("tools/tests/test_check_lock_age.py", "# plants a stale lock and runs check-lock-age\n")
    verdict, evidence = verdict_of(repo, "gate.guards-have-red-tests")
    assert verdict is Verdict.PASSING
    assert "tools/doctor.py" in evidence
    assert "tools/tests/test_doctor.py" not in evidence


def test_hook_scripts_are_not_followed_when_the_gate_never_runs_the_hooks(repo: Repo) -> None:
    _hook_config_shaped(repo)
    repo.write("justfile", "check:\n\ttrue\n")
    assert verdict_of(repo, "gate.guards-have-red-tests")[0] is Verdict.NOT_APPLICABLE


def test_a_just_variable_in_the_recipe_is_expanded_before_scripts_are_found(repo: Repo) -> None:
    repo.write("justfile", "PY := 'uv run python'\ncheck:\n\t{{PY}} tools/check_design.py\n")
    repo.write("tools/check_design.py", "")
    verdict, evidence = verdict_of(repo, "gate.guards-have-red-tests")
    assert verdict is Verdict.FAILING
    assert "tools/check_design.py" in evidence


def test_a_checker_script_the_gate_never_runs_is_flagged(repo: Repo) -> None:
    repo.write("justfile", "check:\n\tpython3 tools/check_text.py\n")
    repo.write("tools/check_text.py", "")
    repo.write("tools/check_design.py", "")
    repo.write("scripts/lint-docs.sh", "")
    repo.write("tools/tests/check_helpers.py", "")
    verdict, evidence = verdict_of(repo, "gate.checkers-wired")
    assert verdict is Verdict.FAILING
    assert "tools/check_design.py" in evidence
    assert "scripts/lint-docs.sh" in evidence
    assert "check_text" not in evidence
    assert "check_helpers" not in evidence


def test_checker_scripts_run_by_the_gate_or_its_hooks_pass(repo: Repo) -> None:
    repo.write("justfile", "check:\n\tpython3 tools/check_text.py\n\tprek run --all-files\n")
    repo.write(
        ".pre-commit-config.yaml", "repos:\n  - repo: local\n    hooks:\n      - id: d\n        entry: uv run tools/check_design.py\n"
    )
    repo.write("tools/check_text.py", "")
    repo.write("tools/check_design.py", "")
    assert verdict_of(repo, "gate.checkers-wired")[0] is Verdict.PASSING


# a2kay upgrade (shelf-nbmm.192): the rendered `images` step runs the checker as a package module; a copy sits in tools/
def test_a_checker_script_run_as_a_package_module_through_an_imported_step_is_wired(repo: Repo) -> None:
    repo.write(
        "justfile",
        'import \'.config/blueprint/images.just\'\n\ncheck: (steps "lint" "images")\nsteps +names:\n\ttrue {{ names }}\nlint:\n\ttrue\n',
    )
    repo.write(
        ".config/blueprint/images.just",
        '[script]\nimages:\n\trc=0\n\tuv run python -I -m blueprint.recipes.check_dockerfile_pins || rc=1\n\texit "$rc"\n',
    )
    repo.write("tools/check_dockerfile_pins.py", "")
    assert verdict_of(repo, "gate.checkers-wired")[0] is Verdict.PASSING


def test_a_module_run_of_another_checker_does_not_wire_a_script_of_a_different_name(repo: Repo) -> None:
    repo.write("justfile", "check:\n\tpython3 -I -m blueprint.recipes.check_dockerfile_pins\n")
    repo.write("tools/check_dockerfile.py", "")
    verdict, evidence = verdict_of(repo, "gate.checkers-wired")
    assert verdict is Verdict.FAILING
    assert "tools/check_dockerfile.py" in evidence


def test_no_checker_scripts_means_the_check_does_not_apply(repo: Repo) -> None:
    repo.write("justfile", "check:\n\ttrue\n")
    assert verdict_of(repo, "gate.checkers-wired")[0] is Verdict.NOT_APPLICABLE


def test_the_untested_script_fix_tells_a_guard_from_a_helper(repo: Repo) -> None:
    # a consumer (shelf-i6k): scripts/container_slot.py is a job queue, and the fix asked it to "plant the violation it guards".
    repo.write("justfile", "check:\n    python3 scripts/container_slot.py\n")
    repo.write("scripts/container_slot.py", "print('slot')\n")
    row = next(r for r in run(repo.root, concern="gate", env=repo.env).rows if r.id == "gate.guards-have-red-tests")
    assert row.verdict is Verdict.FAILING
    assert "for a helper" in row.remediation


def test_an_interpreter_flag_does_not_hide_a_gate_script(repo: Repo) -> None:
    repo.write("justfile", "check: images\nimages:\n\tpython3 -I tools/own_guard.py\n")
    repo.write("tools/own_guard.py", "")
    verdict, evidence = verdict_of(repo, "gate.guards-have-red-tests")
    assert verdict is Verdict.FAILING
    assert "tools/own_guard.py" in evidence


def test_an_unchanged_blueprint_recipe_counts_as_tested_in_the_shelf(repo: Repo) -> None:
    repo.write("justfile", "check: images\nimages:\n\tpython3 -I tools/check_dockerfile_pins.py\n")
    repo.write("tools/check_dockerfile_pins.py", _pins_recipe())
    verdict, evidence = verdict_of(repo, "gate.guards-have-red-tests")
    assert verdict is Verdict.PASSING
    assert "blueprint recipe" in evidence


def test_an_edited_copy_of_a_recipe_needs_its_own_test(repo: Repo) -> None:
    repo.write("justfile", "check: images\nimages:\n\tpython3 -I tools/check_dockerfile_pins.py\n")
    repo.write("tools/check_dockerfile_pins.py", _pins_recipe() + "\n# local change\n")
    assert verdict_of(repo, "gate.guards-have-red-tests")[0] is Verdict.FAILING
