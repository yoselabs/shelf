"""A blocked shelf-pin move refuses `apply` as a whole, and the plan names the blocked decision itself (shelf-nbmm.187, .188).

ogy proof run 6: one removed package (argparse-mcp) blocked the shared-snapshot pin move; the plan named another package and no fix,
and apply wrote with the target engine then rendered with the old pinned one. Now the plan prints the decision and apply writes nothing.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest
from blueprint import receipt, shelf_sources, status, upgrade_steps

from packages.blueprint.tests.apply_plan_support import fake_the_cli_tools

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)  # the test's own `monkeypatch`: one undo order for every patch of `run_process`


_GIT = 'git="https://github.com/yoselabs/shelf"'
_BLOCKED = (
    '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\ndependencies = ["any-agent", "argparse-mcp"]\n'
    f'[tool.uv.sources]\nany-agent = {{{_GIT}, subdirectory="packages/any-agent", tag="blueprint-v1"}}\n'
    f'argparse-mcp = {{{_GIT}, subdirectory="packages/argparse-mcp", tag="blueprint-v1"}}\n'
)
_MOVABLE = (
    '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\ndependencies = ["blueprint"]\n'
    f'[tool.uv.sources]\nblueprint = {{{_GIT}, subdirectory="packages/blueprint", tag="blueprint-v1"}}\n'
)


def _repo_with(repo: Repo, pyproject: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v2")
    repo.write("pyproject.toml", pyproject)
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/blueprint.toml", "")
    repo.commit()


def _found(repo: Repo) -> status.Status:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    return status.build(repo.root, repo.env, planned.run, planned.fixable)


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def test_the_plan_names_the_removed_package_and_its_replacement_not_the_snapshot(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _repo_with(repo, _BLOCKED, monkeypatch)
    shown = status.text(_found(repo))
    blocked = next(line for line in shown.splitlines() if line.lstrip().startswith("blocked: shelf pins"))
    assert "argparse-mcp" in blocked
    assert "use verbs" in blocked
    assert "drop the dependency or waive it" in blocked
    assert "any-agent" in blocked  # what the blocked decision holds back
    assert "Next: blocked" in shown


def test_apply_with_a_blocked_pin_refuses_as_a_whole_naming_the_decision_and_writes_nothing(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _repo_with(repo, _BLOCKED, monkeypatch)
    before = _tree(repo.root)
    found = _found(repo)
    capsys.readouterr()
    assert status.apply(repo.root, repo.env, found.digest) == 2
    err = capsys.readouterr().err
    assert "argparse-mcp" in err
    assert "use verbs" in err
    assert err.rstrip().endswith("apply: nothing written")
    assert _tree(repo.root) == before
    assert repo.git("status", "--porcelain") == ""


def test_the_pin_that_moves_is_synced_before_the_final_render_so_the_new_engine_renders(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _repo_with(repo, _MOVABLE, monkeypatch)
    calls: list[tuple[str, ...]] = []
    tags: list[str] = []

    def record(argv: tuple[str, ...], **_kwargs: object) -> None:
        calls.append(argv)
        if "gate" in argv:
            tags.append(
                'tag="blueprint-v2"' if 'tag="blueprint-v2"' in (repo.root / "pyproject.toml").read_text().replace(" ", "") else "old"
            )

    monkeypatch.setattr(upgrade_steps, "run_process", record)
    status.apply(repo.root, repo.env, _found(repo).digest)
    names = [" ".join(argv[:3]) for argv in calls]
    assert names.index("uv sync --locked") < next(at for at, argv in enumerate(calls) if "gate" in argv)
    assert tags == ['tag="blueprint-v2"']


def test_a_receipt_that_does_not_match_the_bytes_on_disk_fails_the_apply_and_puts_everything_back(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _repo_with(repo, _MOVABLE, monkeypatch)
    before = _tree(repo.root)
    from blueprint import receipt_record  # noqa: PLC0415 -- the one place a test reaches into the recorder

    finish = receipt_record.Recorder.finish

    def finish_then_a_late_write(self: receipt_record.Recorder) -> None:
        finish(self)
        for rel in self.kept:
            path = repo.root / rel
            path.write_text(path.read_text(encoding="utf-8") + "\n# written after the receipt\n", encoding="utf-8")
            break

    monkeypatch.setattr(receipt_record.Recorder, "finish", finish_then_a_late_write)
    capsys.readouterr()
    assert status.apply(repo.root, repo.env, _found(repo).digest) != 0
    assert "receipt" in capsys.readouterr().err
    assert _tree(repo.root) == before
    assert not (repo.root / receipt.FILE).exists()
