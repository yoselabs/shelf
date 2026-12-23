"""Backlog checkpoints, against a fake `bd`: each seen passing and failing on a planted violation."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.beads.backlog import STRICT
from blueprint.init import RECIPES
from blueprint.model import Verdict
from blueprint.runner import run, run_audit

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


def _beads(repo: Repo, *, config: dict[str, str] | None = None, lint_exit: int = 0) -> None:
    repo.write(".beads/config.yaml", "")
    repo.write(".pre-commit-config.yaml", (RECIPES / "pre-commit-config.yaml").read_text())
    repo.write(".gitignore", ".beads.gate.lock*\n")
    repo.write(".claude/settings.json", json.dumps({"env": {"BD_DISABLE_METRICS": "1"}}))
    repo.fake_bd(STRICT if config is None else config, lint_exit=lint_exit, lint_out="shelf-1 missing acceptance criteria")


def _verdicts(repo: Repo) -> dict[str, Verdict]:
    return {r.id: r.verdict for r in run_audit(repo.root, concern="backlog", env=repo.env).rows}


def test_a_strict_quiet_beads_repo_passes_every_backlog_checkpoint(repo: Repo) -> None:
    _beads(repo)
    assert set(_verdicts(repo).values()) == {Verdict.PASSING}


def test_no_beads_means_the_tracker_is_not_set_up_and_beads_checks_do_not_run(repo: Repo) -> None:
    assert _verdicts(repo) == {"backlog.tracker": Verdict.NOT_SET_UP}


@pytest.mark.parametrize(("key", "weak"), [("validation.on-create", "warn"), ("export.auto", "true"), ("no-git-ops", "false")])
def test_a_weakened_setting_fails_strict_config(repo: Repo, key: str, weak: str) -> None:
    _beads(repo, config={**STRICT, key: weak})
    assert _verdicts(repo)["backlog.strict-config"] is Verdict.FAILING


def test_a_setting_from_the_environment_fails_strict_config(repo: Repo) -> None:
    _beads(repo)
    shown = json.loads((repo.bin_dir / "bd.json").read_text())
    shown[0]["source"] = "env"
    (repo.bin_dir / "bd.json").write_text(json.dumps(shown))
    assert _verdicts(repo)["backlog.strict-config"] is Verdict.FAILING


def _show(repo: Repo, *entries: tuple[str, str, str]) -> None:
    """bd's `config show --json` for the strict set, with these (key, value, source) rows added or replacing the key's."""
    keys = {k for k, _, _ in entries}
    rows = [{"key": k, "value": v, "source": "config.yaml"} for k, v in STRICT.items() if k not in keys]
    rows += [{"key": k, "value": v, "source": src} for k, v, src in entries]
    (repo.bin_dir / "bd.json").write_text(json.dumps(rows))


@pytest.mark.parametrize("reverse", [False, True])
def test_a_value_only_in_bds_database_fails_whatever_order_bd_lists_it_in(repo: Repo, reverse: bool) -> None:
    # a consumer: `bd config set import.auto false` wrote the database; bd then listed the key twice
    # (default true, database false) in random order, and the verdict flipped between runs.
    _beads(repo)
    pair = [("import.auto", "true", "default"), ("import.auto", "false", "database")]
    _show(repo, *(pair[::-1] if reverse else pair))
    row = next(r for r in run_audit(repo.root, concern="backlog", env=repo.env).rows if r.id == "backlog.strict-config")
    assert row.verdict is Verdict.FAILING
    assert "import.auto" in row.evidence
    assert ".beads/config.yaml" in row.evidence
    assert ".beads/config.yaml" in row.remediation
    assert "bd config set import.auto" not in row.remediation


@pytest.mark.parametrize("reverse", [False, True])
def test_config_yaml_outranks_a_duplicate_default_whatever_the_order(repo: Repo, reverse: bool) -> None:
    _beads(repo)
    pair = [("import.auto", "true", "default"), ("import.auto", "false", "config.yaml")]
    _show(repo, *(pair[::-1] if reverse else pair))
    assert _verdicts(repo)["backlog.strict-config"] is Verdict.PASSING


def test_a_strict_value_that_only_the_default_supplies_fails(repo: Repo) -> None:
    _beads(repo)
    _show(repo, ("export.auto", "false", "default"))
    assert _verdicts(repo)["backlog.strict-config"] is Verdict.FAILING


def test_a_tracked_jsonl_export_fails(repo: Repo) -> None:
    _beads(repo)
    repo.write(".beads/issues.jsonl", "{}\n")
    repo.commit()
    assert _verdicts(repo)["backlog.no-tracked-export"] is Verdict.FAILING


def test_an_ignored_issues_jsonl_still_fails_and_says_to_delete_it(repo: Repo) -> None:
    _beads(repo)
    repo.write(".beads/.gitignore", "*.jsonl\n")
    repo.write(".beads/issues.jsonl", "{}\n")
    repo.commit()
    verdicts = _verdicts(repo)
    assert verdicts["backlog.no-tracked-export"] is Verdict.PASSING
    assert verdicts["backlog.no-export-file"] is Verdict.FAILING


def test_no_issues_jsonl_passes(repo: Repo) -> None:
    _beads(repo)
    assert _verdicts(repo)["backlog.no-export-file"] is Verdict.PASSING


@pytest.mark.parametrize("plant", ["local-file", "session-env"])
def test_a_local_override_fails(repo: Repo, plant: str) -> None:
    _beads(repo)
    if plant == "local-file":
        repo.write(".beads/config.local.yaml", "validation:\n  on-create: none\n")
    else:
        repo.write(".claude/settings.json", json.dumps({"env": {"BD_DISABLE_METRICS": "1", "BD_VALIDATION_ON_CREATE": "none"}}))
    assert _verdicts(repo)["backlog.no-local-override"] is Verdict.FAILING


def test_a_bead_failing_lint_fails(repo: Repo) -> None:
    _beads(repo, lint_exit=1)
    assert _verdicts(repo)["backlog.lint"] is Verdict.FAILING


def test_a_blocked_bead_is_linted_too(repo: Repo) -> None:
    # `bd lint` alone reads only `open`; a blocked bead turns ready when its blocker closes, so it needs criteria too.
    _beads(repo)
    real = (repo.bin_dir / "bd").read_text()
    (repo.bin_dir / "bd").write_text(
        real.replace(
            'if [ "$1" = lint ]',
            'if [ "$1" = lint ] && [ "$3" = blocked ]; then echo "x-9 [task]: t"; exit 1; fi\nif [ "$1" = lint ]',
            1,
        )
    )
    row = next(r for r in run_audit(repo.root, concern="backlog", env=repo.env).rows if r.id == "backlog.lint")
    assert row.verdict is Verdict.FAILING
    assert "x-9" in row.evidence


_LINT = """Template warnings (3 issues, 4 warnings):

app-p6hj [epic]: Search rewrite
  \u26a0 Missing: ## Success Criteria

app-aa11 [bug]: Crash on empty query
  \u26a0 Missing: ## Steps to Reproduce
  \u26a0 Missing: ## Acceptance Criteria

app-bb22 [task]: Rename the thing
  \u26a0 Missing: ## Acceptance Criteria
"""


def test_lint_evidence_counts_beads_and_missing_sections_and_names_the_first_few(repo: Repo) -> None:
    # a consumer printed `Template warnings (166 issues, 202 warnings): /  / app-p6hj [epic]: ...`: blank lines as
    # empty segments, one bead named, nothing to size the cleanup by.
    repo.write(".beads/config.yaml", "")
    repo.fake_bd(STRICT, lint_exit=1, lint_out=_LINT)
    row = next(r for r in run_audit(repo.root, concern="backlog", env=repo.env).rows if r.id == "backlog.lint")
    assert row.verdict is Verdict.FAILING
    assert row.evidence == (
        "3 beads miss sections: Acceptance Criteria x2, Steps to Reproduce x1, Success Criteria x1; first: app-p6hj, app-aa11, app-bb22"
    )


def test_lint_evidence_caps_the_bead_list_at_five_and_keeps_the_total(repo: Repo) -> None:
    beads = "".join(f"x-{i} [task]: t\n  \u26a0 Missing: ## Acceptance Criteria\n\n" for i in range(8))
    repo.write(".beads/config.yaml", "")
    repo.fake_bd(STRICT, lint_exit=1, lint_out=f"Template warnings (8 issues, 8 warnings):\n\n{beads}")
    row = next(r for r in run_audit(repo.root, concern="backlog", env=repo.env).rows if r.id == "backlog.lint")
    assert row.evidence.startswith("8 beads miss sections: Acceptance Criteria x8; first: x-0, x-1, x-2, x-3, x-4")
    assert "x-5" not in row.evidence


def test_a_second_backlog_file_fails(repo: Repo) -> None:
    _beads(repo)
    repo.write("TODO.md", "- [ ] something\n")
    assert _verdicts(repo)["backlog.no-tracker-file"] is Verdict.FAILING


def test_bd_missing_is_not_checked_never_a_pass(repo: Repo) -> None:
    _beads(repo)
    repo.env["PATH"] = "/nonexistent"
    verdicts = _verdicts(repo)
    assert verdicts["backlog.strict-config"] is Verdict.NOT_CHECKED
    assert verdicts["backlog.lint"] is Verdict.NOT_CHECKED


def test_the_gate_run_leaves_out_what_needs_bds_database(repo: Repo) -> None:
    _beads(repo)
    ids = {r.id for r in run(repo.root, concern="backlog", env=repo.env).rows}
    assert "backlog.strict-config" not in ids
    assert "backlog.lint" not in ids
    assert "backlog.no-tracked-export" in ids


def test_bds_root_lock_file_must_be_git_ignored(repo: Repo) -> None:
    # bd 1.3.1 writes .beads.gate.lock beside .beads/; a consumer's audit found it untracked in `git status` (2026-10-11).
    _beads(repo)
    (repo.root / ".gitignore").unlink()
    verdict = _verdicts(repo)["backlog.lock-ignored"]
    assert verdict is Verdict.FAILING
    repo.write(".gitignore", ".beads.gate.lock*\n")
    assert _verdicts(repo)["backlog.lock-ignored"] is Verdict.PASSING


def test_a_clone_whose_bd_database_does_not_answer_fails_lint(repo: Repo) -> None:
    # a consumer (shelf-9g7): an uninitialized database made `bd lint` say "0 issues checked" and exit 0.
    _beads(repo)
    real = (repo.bin_dir / "bd").read_text()
    (repo.bin_dir / "bd").write_text(
        real.replace(
            'if [ "$1" = lint ]', 'if [ "$1" = list ]; then echo "Error: no beads database found" >&2; exit 1; fi\nif [ "$1" = lint ]', 1
        )
    )
    row = next(r for r in run_audit(repo.root, concern="backlog", env=repo.env).rows if r.id == "backlog.lint")
    assert row.verdict is Verdict.FAILING
    assert "bd bootstrap" in row.remediation


def test_an_uninitialized_database_gets_the_fix_bootstrap_alone_cannot_make(repo: Repo) -> None:
    _beads(repo)
    real = (repo.bin_dir / "bd").read_text()
    (repo.bin_dir / "bd").write_text(
        real.replace(
            'if [ "$1" = lint ]',
            'if [ "$1" = list ]; then echo "Error: database not initialized: issue_prefix missing" >&2; exit 1; fi\nif [ "$1" = lint ]',
            1,
        )
    )
    row = next(r for r in run_audit(repo.root, concern="backlog", env=repo.env).rows if r.id == "backlog.lint")
    assert "embeddeddolt.broken" in row.remediation


# a consumer, 2026-10-11: `bd bootstrap` in a fresh clone rewrites .beads/metadata.json without a final newline, so an
# end-of-file-fixer over every file failed `just check` in every new clone.
_FIXER = (
    "repos:\n- repo: https://github.com/pre-commit/pre-commit-hooks\n  rev: v6.0.0\n  hooks:\n"
    "  - id: end-of-file-fixer\n{extra}  - id: check-yaml\n"
)


def test_a_whitespace_fixer_hook_over_beads_files_fails(repo: Repo) -> None:
    _beads(repo)
    repo.write(".pre-commit-config.yaml", _FIXER.format(extra=""))
    assert _verdicts(repo)["backlog.hooks-spare-beads"] is Verdict.FAILING


def test_a_whitespace_hook_never_seen_failing_on_beads_files_is_not_judged(repo: Repo) -> None:
    _beads(repo)
    repo.write(".pre-commit-config.yaml", _FIXER.format(extra="    exclude: ^\\.beads/\n").replace("check-yaml", "trailing-whitespace"))
    assert _verdicts(repo)["backlog.hooks-spare-beads"] is Verdict.PASSING


def test_a_fixer_hook_that_excludes_beads_passes(repo: Repo) -> None:
    _beads(repo)
    repo.write(".pre-commit-config.yaml", _FIXER.format(extra="    exclude: ^\\.beads/\n"))
    assert _verdicts(repo)["backlog.hooks-spare-beads"] is Verdict.PASSING


def test_a_top_level_exclude_of_beads_covers_every_hook(repo: Repo) -> None:
    _beads(repo)
    repo.write(".pre-commit-config.yaml", "exclude: ^(\\.beads/|vendor/)\n" + _FIXER.format(extra=""))
    assert _verdicts(repo)["backlog.hooks-spare-beads"] is Verdict.PASSING


def _remote(repo: Repo, remote: str | None, origin: str | None) -> Verdict:
    _beads(repo)
    if remote:
        repo.write(".beads/config.yaml", f'no-git-ops: true\nsync:\n    remote: "{remote}"\n')
    if origin:
        repo.git("remote", "add", "origin", origin)
    repo.commit()
    return _verdicts(repo)["backlog.no-duplicate-remote"]


@pytest.mark.parametrize(
    "remote",
    [
        "git+https://github.com/o/r.git",
        "git+ssh://git@github.com/o/r.git",
        "git@github.com:o/r.git",
    ],
)
def test_a_sync_remote_that_repeats_origin_in_any_transport_fails(repo: Repo, remote: str) -> None:
    assert _remote(repo, remote, "https://github.com/o/r.git") is Verdict.FAILING


def test_a_sync_remote_naming_another_repository_passes(repo: Repo) -> None:
    assert _remote(repo, "git+https://github.com/o/other.git", "https://github.com/o/r.git") is Verdict.PASSING


def test_the_line_bootstrap_appends_uncommitted_passes_and_staged_fails(repo: Repo) -> None:
    _beads(repo)
    repo.write(".beads/config.yaml", "no-git-ops: true\n")
    repo.git("remote", "add", "origin", "https://github.com/o/r.git")
    repo.commit()
    repo.write(".beads/config.yaml", 'no-git-ops: true\n\nsync:\n    remote: "https://github.com/o/r.git"\n')
    assert _verdicts(repo)["backlog.no-duplicate-remote"] is Verdict.PASSING
    repo.git("add", ".beads/config.yaml")
    assert _verdicts(repo)["backlog.no-duplicate-remote"] is Verdict.FAILING


def test_a_config_git_does_not_track_yet_is_read_from_disk(repo: Repo) -> None:
    _beads(repo)
    repo.git("remote", "add", "origin", "https://github.com/o/r.git")
    repo.write(".beads/config.yaml", 'sync:\n    remote: "https://github.com/o/r.git"\n')
    assert _verdicts(repo)["backlog.no-duplicate-remote"] is Verdict.FAILING


def test_no_sync_remote_passes(repo: Repo) -> None:
    assert _remote(repo, None, "https://github.com/o/r.git") is Verdict.PASSING


def test_a_beads_repo_whose_hook_config_lacks_bds_events_fails_the_beads_hooks_row(repo: Repo) -> None:
    _beads(repo)
    repo.write(".pre-commit-config.yaml", "repos: []\n")
    assert _verdicts(repo)["backlog.hooks-recipe"] is Verdict.FAILING


def test_a_beads_repo_without_a_hook_config_is_not_set_up(repo: Repo) -> None:
    _beads(repo)
    (repo.root / ".pre-commit-config.yaml").unlink()
    assert _verdicts(repo)["backlog.hooks-recipe"] is Verdict.NOT_SET_UP


def _worktree(repo: Repo) -> Path:
    _beads(repo)
    repo.commit()
    folder = repo.root.parent / f"{repo.root.name}-wt"
    repo.git("worktree", "add", str(folder), "-b", "wt")
    return folder


def test_a_worktree_with_its_own_bd_database_fails(repo: Repo) -> None:
    folder = _worktree(repo)
    (folder / ".beads" / "embeddeddolt").mkdir(parents=True)
    row = {r.id: r for r in run(folder, concern="backlog", env=repo.env).rows}["backlog.worktree-database"]
    assert row.verdict is Verdict.FAILING
    assert "BEADS_DIR" in row.evidence


def test_a_worktree_without_its_own_database_passes(repo: Repo) -> None:
    folder = _worktree(repo)
    row = {r.id: r for r in run(folder, concern="backlog", env=repo.env).rows}["backlog.worktree-database"]
    assert row.verdict is Verdict.PASSING


def test_the_main_checkout_may_hold_the_database(repo: Repo) -> None:
    _beads(repo)
    (repo.root / ".beads" / "embeddeddolt").mkdir(parents=True)
    assert _verdicts(repo)["backlog.worktree-database"] is Verdict.PASSING


def test_a_database_with_a_dolt_remote_passes_sync_remote(repo: Repo) -> None:
    _beads(repo)
    row = next(r for r in run_audit(repo.root, concern="backlog", env=repo.env).rows if r.id == "backlog.sync-remote")
    assert row.verdict is Verdict.PASSING
    assert "origin" in row.evidence


def test_a_database_with_no_dolt_remote_fails_sync_remote(repo: Repo) -> None:
    # yosefactory 2026-12-07: a fresh database had no remote and every git push failed in the pre-push `bd sync`.
    _beads(repo)
    repo.fake_bd(STRICT, remotes=())
    row = next(r for r in run_audit(repo.root, concern="backlog", env=repo.env).rows if r.id == "backlog.sync-remote")
    assert row.verdict is Verdict.FAILING
    assert "bd sync --yes" in row.remediation


def test_sync_remote_is_left_out_of_the_gate_run(repo: Repo) -> None:
    _beads(repo)
    assert "backlog.sync-remote" not in {r.id for r in run(repo.root, concern="backlog", env=repo.env).rows}


def _sync_remote(repo: Repo) -> tuple[Verdict, str]:
    row = next(r for r in run_audit(repo.root, concern="backlog", env=repo.env).rows if r.id == "backlog.sync-remote")
    return row.verdict, row.evidence


def test_a_dolt_remote_that_does_not_exist_fails_sync_remote(repo: Repo) -> None:
    # A remote that is configured but goes nowhere fails every push as surely as no remote at all.
    _beads(repo)
    repo.fake_bd(STRICT, remote_url=f"git+file://{repo.root.parent}/no-such-remote.git")
    verdict, evidence = _sync_remote(repo)
    assert verdict is Verdict.FAILING
    assert "no-such-remote" in evidence


def _fake_ssh(repo: Repo, message: str) -> None:
    (repo.bin_dir / "ssh").write_text(f"#!/bin/sh\necho '{message}' >&2\nexit 255\n")
    (repo.bin_dir / "ssh").chmod(0o755)


def test_a_dolt_remote_this_machine_cannot_authenticate_to_fails(repo: Repo) -> None:
    _beads(repo)
    repo.fake_bd(STRICT, remote_url="git+ssh://git@github.com/o/r.git")
    _fake_ssh(repo, "git@github.com: Permission denied (publickey).")
    verdict, evidence = _sync_remote(repo)
    assert verdict is Verdict.FAILING
    assert "Permission denied" in evidence


def test_a_network_failure_leaves_sync_remote_not_checked(repo: Repo) -> None:
    _beads(repo)
    repo.fake_bd(STRICT, remote_url="git+ssh://git@github.com/o/r.git")
    _fake_ssh(repo, "ssh: Could not resolve hostname github.com: Temporary failure in name resolution")
    assert _sync_remote(repo)[0] is Verdict.NOT_CHECKED
