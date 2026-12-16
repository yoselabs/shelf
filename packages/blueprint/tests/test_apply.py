"""`blueprint apply`: a failing role row's install fix, shown as a diff first, applied only on the owner's yes (ADR 0042)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint import apply
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_ROW = "stack.node.coverage"
_PACKAGE = {
    "engines": {"node": ">=24"},
    "packageManager": "pnpm@10.0.0",
    "scripts": {"test": "node --test"},
    "devDependencies": {"knip": "5.0.0"},
}


def _node_script_project(repo: Repo) -> None:
    """A node project whose tests are `node --test` and which has no coverage tool."""
    repo.write("package.json", json.dumps(_PACKAGE))
    repo.write("pnpm-lock.yaml", "lockfileVersion: 9\n")
    repo.write("justfile", "check:\n\tpnpm test\n")


def _row(repo: Repo) -> Verdict:
    return next(r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)


class _FakePnpm:
    """Stands in for `pnpm add -D -E c8`: records the call and writes the dependency the way pnpm would."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], cwd: Path) -> int:
        self.calls.append(argv)
        manifest = cwd / "package.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["devDependencies"]["c8"] = "10.1.3"
        manifest.write_text(json.dumps(data), encoding="utf-8")
        return 0


def test_a_node_project_with_no_coverage_tool_fails_the_coverage_row(repo: Repo) -> None:
    _node_script_project(repo)
    assert _row(repo) in {Verdict.FAILING, Verdict.NOT_SET_UP}


def test_without_the_owners_yes_the_fix_is_a_diff_and_nothing_is_written(repo: Repo) -> None:
    _node_script_project(repo)
    before = (repo.root / "package.json").read_text(encoding="utf-8")
    pnpm = _FakePnpm(repo.root)
    shown = apply.apply(repo.root, _ROW, yes=False, runner=pnpm)
    assert shown.applied is False
    assert "c8 --check-coverage --lines 80 node --test" in shown.diff
    assert "pnpm add -D -E c8" in shown.diff
    assert pnpm.calls == []
    assert (repo.root / "package.json").read_text(encoding="utf-8") == before


def test_with_the_owners_yes_c8_is_installed_and_the_row_passes(repo: Repo) -> None:
    _node_script_project(repo)
    pnpm = _FakePnpm(repo.root)
    done = apply.apply(repo.root, _ROW, yes=True, runner=pnpm)
    assert done.applied is True
    assert pnpm.calls == [["pnpm", "add", "-D", "-E", "c8"]]
    manifest = json.loads((repo.root / "package.json").read_text(encoding="utf-8"))
    assert manifest["scripts"]["test"] == "c8 --check-coverage --lines 80 node --test"
    assert manifest["devDependencies"]["c8"] == "10.1.3"
    assert _row(repo) is Verdict.PASSING


def test_a_row_that_already_passes_has_nothing_to_apply(repo: Repo) -> None:
    _node_script_project(repo)
    apply.apply(repo.root, _ROW, yes=True, runner=_FakePnpm(repo.root))
    again = apply.apply(repo.root, _ROW, yes=True, runner=_FakePnpm(repo.root))
    assert again.applied is False
    assert again.diff == ""


def test_a_row_with_no_applicable_fix_says_so(repo: Repo) -> None:
    _node_script_project(repo)
    result = apply.apply(repo.root, "stack.node.spelling", yes=True, runner=_FakePnpm(repo.root))
    assert result.applied is False
    assert "no fix Blueprint can apply" in result.message


def test_the_cli_verb_is_a_dry_run_until_yes(repo: Repo) -> None:
    from blueprint.testing import run_cli  # noqa: PLC0415 -- only this test drives the command line

    _node_script_project(repo)
    shown = run_cli(["apply", _ROW, "--repo", str(repo.root)])
    assert shown.returncode == 0
    assert "pnpm add -D -E c8" in shown.stdout
    assert "c8" not in (repo.root / "package.json").read_text(encoding="utf-8")
