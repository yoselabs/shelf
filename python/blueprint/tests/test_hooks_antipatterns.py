from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import Context, Verdict
from blueprint.profile import detect, load_state
from blueprint.runner import run

from blueprint import apply as row_fixes
from blueprint import beads_sync

if TYPE_CHECKING:
    from blueprint.testing import Repo

_GOOD = """\
repos:
- repo: local
  hooks:
  - id: ruff
    name: ruff
    entry: ruff check
    language: system
    stages: [pre-commit]
  - id: gate
    name: just check
    entry: uv run --frozen python -m gate_runner pre-push --gate check -- uv run --frozen just check
    language: system
    always_run: true
    pass_filenames: false
    stages: [pre-push]
"""


def _hook(hook_id: str, entry: str, *, stages: str | None = "[pre-commit]", extra: str = "") -> str:
    lines = f"  - id: {hook_id}\n    name: {hook_id}\n    entry: {entry}\n    language: system\n"
    return lines + (f"    stages: {stages}\n" if stages else "") + extra


def _rows(repo: Repo, config: str | None) -> dict[str, tuple[Verdict, str]]:
    repo.write("README.md", "x\n")
    if config is not None:
        repo.write(".pre-commit-config.yaml", config)
    repo.commit()
    return {r.id: (r.verdict, r.evidence) for r in run(repo.root, concern="hooks", env=repo.env).rows}


def test_a_lean_config_passes_every_hook_checkpoint(repo: Repo) -> None:
    rows = _rows(repo, _GOOD)
    assert {v for v, _ in rows.values()} == {Verdict.PASSING}
    assert len(rows) == 8


def test_a_repo_without_a_hook_config_has_nothing_to_judge(repo: Repo) -> None:
    rows = _rows(repo, None)
    assert {v for v, _ in rows.values()} == {Verdict.NOT_APPLICABLE}


@pytest.mark.parametrize("entry", ["uv run pytest -q", "just check", "dotnet test"])
def test_tests_at_commit_fail_and_name_the_line(repo: Repo, entry: str) -> None:
    verdict, evidence = _rows(repo, _GOOD + _hook("slow", entry))["hooks.no-tests-at-commit"]
    assert verdict is Verdict.FAILING
    assert "slow" in evidence
    assert "line 16" in evidence


@pytest.mark.parametrize("entry", ["uv run blueprint gate test", "just test"])
def test_the_keyed_test_entry_is_allowed_at_commit(repo: Repo, entry: str) -> None:
    assert _rows(repo, _GOOD + _hook("keyed", entry))["hooks.no-tests-at-commit"][0] is Verdict.PASSING


@pytest.mark.parametrize("entry", ["just test-all", "uv run blueprint gate test && uv run pytest -q"])
def test_the_whole_suite_stays_rejected_at_commit(repo: Repo, entry: str) -> None:
    assert _rows(repo, _GOOD + _hook("slow", entry))["hooks.no-tests-at-commit"][0] is Verdict.FAILING


def test_a_hook_without_stages_runs_at_commit(repo: Repo) -> None:
    verdict, _ = _rows(repo, _GOOD + _hook("slow", "uv run pytest", stages=None))["hooks.no-tests-at-commit"]
    assert verdict is Verdict.FAILING


def test_tests_in_pre_push_are_fine(repo: Repo) -> None:
    config = _GOOD + _hook("slow", "uv run pytest", stages="[pre-push]")
    assert _rows(repo, config)["hooks.no-tests-at-commit"][0] is Verdict.PASSING


def test_a_pre_push_hook_that_is_not_the_gate_fails(repo: Repo) -> None:
    verdict, evidence = _rows(repo, _GOOD + _hook("lint-all", "ruff check .", stages="[pre-push]"))["hooks.pre-push-is-the-gate"]
    assert verdict is Verdict.FAILING
    assert "lint-all" in evidence


def test_bds_pre_push_hooks_are_not_a_second_gate(repo: Repo) -> None:
    config = (
        _GOOD + _hook("bd-pre-push", "bd hooks run pre-push", stages="[pre-push]") + _hook("bd-sync-push", "bd sync", stages="[pre-push]")
    )
    assert _rows(repo, config)["hooks.pre-push-is-the-gate"][0] is Verdict.PASSING


def test_git_lfs_push_is_not_a_second_gate(repo: Repo) -> None:
    entry = "sh -c 'git lfs push --all \"$PRE_COMMIT_REMOTE_NAME\"'"
    config = _GOOD + _hook("git-lfs-push", entry, stages="[pre-push]")
    assert _rows(repo, config)["hooks.pre-push-is-the-gate"][0] is Verdict.PASSING


def test_a_gate_behind_a_wrapper_script_is_the_gate(repo: Repo) -> None:
    repo.write("tools/gate_hook.sh", "#!/usr/bin/env bash\nset -euo pipefail\nuv run just check\n")
    wrapped = _rows(repo, _GOOD + _hook("gate2", "bash tools/gate_hook.sh", stages="[pre-push]"))["hooks.pre-push-is-the-gate"]
    assert wrapped[0] is Verdict.PASSING
    repo.write("tools/lint_hook.sh", "#!/usr/bin/env bash\nruff check .\n")
    other = _rows(repo, _GOOD + _hook("lint2", "bash tools/lint_hook.sh", stages="[pre-push]"))["hooks.pre-push-is-the-gate"]
    assert other[0] is Verdict.FAILING


@pytest.mark.parametrize(
    "entry",
    ["ruff check || true", "sh -c 'ruff check; exit 0'", "ruff check || :", "sh -c 'ruff check || exit 0'"],
)
def test_a_hook_that_always_exits_zero_fails(repo: Repo, entry: str) -> None:
    verdict, evidence = _rows(repo, _GOOD + _hook("soft", entry))["hooks.fail-closed"]
    assert verdict is Verdict.FAILING
    assert "soft" in evidence


def test_bds_sync_that_exits_zero_on_success_is_fail_closed(repo: Repo) -> None:
    entry = "sh -c 'bd sync && exit 0; echo FAILED >&2; test -n \"${OPTIONAL:-}\"'"
    assert _rows(repo, _GOOD + _hook("bd-sync-push", entry, stages="[pre-push]"))["hooks.fail-closed"][0] is Verdict.PASSING


@pytest.mark.parametrize("path", ["$SHELF_HOME/tools/guard.py", "../shelf/tools/guard.py", "~/Workspaces/shelf/tools/guard.py"])
def test_a_hook_resolved_through_a_shelf_clone_fails(repo: Repo, path: str) -> None:
    verdict, evidence = _rows(repo, _GOOD + _hook("guard", f"python3 {path}"))["hooks.no-clone-path"]
    assert verdict is Verdict.FAILING
    assert "guard" in evidence


def test_a_hook_through_a_pinned_dependency_passes_the_clone_check(repo: Repo) -> None:
    assert _rows(repo, _GOOD + _hook("guard", "uv run blueprint gate guard"))["hooks.no-clone-path"][0] is Verdict.PASSING


def test_a_gate_hook_that_can_be_skipped_fails(repo: Repo) -> None:
    config = _GOOD.replace("    always_run: true\n", "")
    verdict, evidence = _rows(repo, config)["hooks.gate-always-runs"]
    assert verdict is Verdict.FAILING
    assert "always_run" in evidence


def test_a_gate_hook_filtered_by_files_fails(repo: Repo) -> None:
    config = _GOOD.replace("    always_run: true\n", "    always_run: true\n    files: ^src/\n")
    assert _rows(repo, config)["hooks.gate-always-runs"][0] is Verdict.FAILING


def test_a_repo_with_no_gate_hook_leaves_it_to_the_recipe_checkpoint(repo: Repo) -> None:
    verdict, _ = _rows(repo, _hook("ruff", "ruff check"))["hooks.gate-always-runs"]
    assert verdict is Verdict.NOT_APPLICABLE


def _beads_rows(repo: Repo, config: str) -> dict[str, tuple[Verdict, str]]:
    repo.write(".beads/config.yaml", "no-git-ops: true\n")
    return _rows(repo, config)


_SYNC_COMMAND = "uv run --frozen blueprint task-sync"
_SYNC_HOOKS = _hook("bd-sync-push", _SYNC_COMMAND, stages="[pre-push]") + _hook(
    "bd-sync-pull", _SYNC_COMMAND, stages="[post-merge, post-checkout]"
)


def test_a_beads_repo_that_syncs_at_push_merge_and_checkout_passes(repo: Repo) -> None:
    repo.write(".beads/config.yaml", "no-git-ops: true\n")
    context = Context(repo=repo.root, profile=detect(repo.root, load_state(repo.root)), env=repo.env)
    for path, text in {**beads_sync.session_files(context)}.items():
        repo.write(path, text)
    assert _beads_rows(repo, _GOOD + _SYNC_HOOKS)["hooks.beads-sync"][0] is Verdict.PASSING


def test_foreground_sync_hooks_need_the_managed_upgrade(repo: Repo) -> None:
    old = _SYNC_HOOKS.replace(_SYNC_COMMAND, "bd sync")
    verdict, evidence = _beads_rows(repo, _GOOD + old)["hooks.beads-sync"]
    assert verdict is Verdict.FAILING
    assert "detached" in evidence


@pytest.mark.parametrize("suffix", ["", " --status", " && echo hidden"])
def test_only_the_exact_task_sync_command_is_allowed_beside_the_gate(repo: Repo, suffix: str) -> None:
    config = _GOOD + _hook("bd-sync-push", _SYNC_COMMAND + suffix, stages="[pre-push]")
    verdict, _ = _rows(repo, config)["hooks.pre-push-is-the-gate"]
    assert verdict is (Verdict.FAILING if suffix else Verdict.PASSING)


def test_apply_upgrades_foreground_sync_and_both_agent_hosts_without_transport(repo: Repo) -> None:
    repo.write(".beads/config.yaml", "no-git-ops: true\n")
    repo.write(".codex/hooks.json", '{"hooks": {"UserPromptSubmit": []}}\n')
    old = _GOOD + _SYNC_HOOKS.replace(_SYNC_COMMAND, "bd sync")
    assert _beads_rows(repo, old)["hooks.beads-sync"][0] is Verdict.FAILING
    fixed = row_fixes.apply(repo.root, "hooks.beads-sync", yes=True, env=repo.env)
    assert fixed.applied, fixed.message
    assert _beads_rows(repo, (repo.root / ".pre-commit-config.yaml").read_text())["hooks.beads-sync"][0] is Verdict.PASSING
    assert "UserPromptSubmit" in (repo.root / ".codex/hooks.json").read_text()


def test_a_beads_repo_pushing_with_bare_dolt_push_and_never_pulling_fails(repo: Repo) -> None:
    config = _GOOD + _hook("bd-dolt-push", "bd dolt push", stages="[pre-push]")
    verdict, evidence = _beads_rows(repo, config)["hooks.beads-sync"]
    assert verdict is Verdict.FAILING
    assert "pre-push" in evidence
    assert "post-checkout" in evidence


def test_a_repo_without_beads_is_not_asked_for_bd_sync(repo: Repo) -> None:
    assert "hooks.beads-sync" not in _rows(repo, _GOOD)


def test_an_unquoted_colon_space_in_an_entry_fails_and_names_the_line(repo: Repo) -> None:
    config = _GOOD + _hook("bad", "sh -c 'echo FAILED: now'")
    verdict, evidence = _rows(repo, config)["hooks.parses"]
    assert verdict is Verdict.FAILING
    assert "line 18" in evidence


def test_a_quoted_entry_with_a_colon_is_readable(repo: Repo) -> None:
    config = _GOOD + _hook("ok", "\"sh -c 'echo FAILED: now'\"")
    assert _rows(repo, config)["hooks.parses"][0] is Verdict.PASSING


_RECIPE_GATE = "uv run --frozen python -m gate_runner pre-push --gate check -- uv run --frozen just check"


def test_a_hook_entry_hand_edited_away_from_the_recipe_is_drift(repo: Repo) -> None:
    config = _GOOD.replace(_RECIPE_GATE, "uv run just check")
    verdict, evidence = _rows(repo, config)["hooks.entry-is-the-recipe"]
    assert verdict is Verdict.FAILING
    assert "gate" in evidence
    assert _RECIPE_GATE in evidence


def test_a_hook_entry_that_is_the_recipe_passes_and_other_hooks_are_free(repo: Repo) -> None:
    assert _rows(repo, _GOOD + _hook("mine", "uv run my-lint"))["hooks.entry-is-the-recipe"][0] is Verdict.PASSING


def test_the_recipe_entry_names_the_project_in_a_module_folder(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    plain = _rows(repo, _GOOD)["hooks.entry-is-the-recipe"]
    assert plain[0] is Verdict.FAILING
    assert "uv run --project backend --frozen python -m gate_runner" in plain[1]
