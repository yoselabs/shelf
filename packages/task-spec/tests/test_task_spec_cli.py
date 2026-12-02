"""The `task-spec` command: lint one, lint scan, template, queue."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

import pytest
from verb_cli.testing import assert_help_tree

from task_spec.cli import build_cli, main
from task_spec.lint import lint
from task_spec.parse import parse_task
from task_spec.template import template

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

BAD: dict[str, object] = {"id": "x-1", "title": "Bad", "description": "## Why\nw\n", "labels": [], "status": "open"}
OWNED: dict[str, object] = {
    "id": "x-2",
    "title": "Owned",
    "description": "## Why\nw\n",
    "labels": [],
    "status": "open",
    "metadata": {"trust": "owned"},
}


class FakeBd:
    """Stands in for the tracker command: answers `show ID` and `list` per working directory."""

    def __init__(self, by_dir: dict[Path, list[dict[str, object]]]) -> None:
        self.by_dir = by_dir
        self.calls: list[tuple[Sequence[str], Path]] = []

    def __call__(self, args: Sequence[str], cwd: Path) -> str:
        self.calls.append((args, cwd))
        issues = self.by_dir.get(cwd, [])
        if args[0] == "show":
            return json.dumps([i for i in issues if i["id"] == args[1]])
        return json.dumps(issues)


def repo(base: Path, name: str, *, main_checkout: bool = True) -> Path:
    root = base / name
    (root / ".beads").mkdir(parents=True)
    if main_checkout:
        (root / ".beads" / "embeddeddolt").mkdir()
    else:
        (root / ".beads" / "redirect").write_text("../main/.beads")
    return root


def test_lint_one_prints_findings_with_remedy_and_exits_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo(tmp_path, "r")
    code = main(["lint", "one", "x-1"], runner=FakeBd({root: [BAD]}), cwd=root, workspaces=tmp_path)
    out = capsys.readouterr().out
    assert code == 1
    assert "decision-quote" in out
    assert "owner" in out


def test_lint_one_json_lists_the_finding_fields(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo(tmp_path, "r")
    main(["lint", "one", "x-1", "--json"], runner=FakeBd({root: [BAD]}), cwd=root, workspaces=tmp_path)
    rows = json.loads(capsys.readouterr().out)
    quote = next(r for r in rows if r["rule"] == "decision-quote")
    assert quote["remedy"] == "owner"
    assert set(quote) == {"task", "repo", "rule", "remedy", "why", "fix"}


def test_lint_one_on_an_unknown_task_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo(tmp_path, "r")
    assert main(["lint", "one", "nope"], runner=FakeBd({root: []}), cwd=root, workspaces=tmp_path) == 2
    assert "nope" in capsys.readouterr().err


def test_scan_all_repos_lists_main_checkouts_and_skips_redirects(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    first = repo(tmp_path, "first")
    second = repo(tmp_path, "second")
    wt = repo(tmp_path, "worktree", main_checkout=False)
    (tmp_path / "plain").mkdir()
    fake = FakeBd({first: [BAD], second: [{**BAD, "id": "y-1"}], wt: [{**BAD, "id": "z-1"}]})
    code = main(["lint", "scan", "--all-repos", "--json"], runner=fake, cwd=tmp_path, workspaces=tmp_path)
    rows = json.loads(capsys.readouterr().out)
    assert code == 1
    assert {(r["repo"], r["task"]) for r in rows} == {("first", "x-1"), ("second", "y-1")}
    assert wt not in {c[1] for c in fake.calls}


def test_scan_skips_closed_tasks_and_exits_0_when_clean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo(tmp_path, "r")
    assert main(["lint", "scan", "--json"], runner=FakeBd({root: [{**BAD, "status": "closed"}]}), cwd=root, workspaces=tmp_path) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_scan_table_groups_by_task(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo(tmp_path, "r")
    main(["lint", "scan"], runner=FakeBd({root: [BAD]}), cwd=root, workspaces=tmp_path)
    out = capsys.readouterr().out
    assert out.splitlines()[0].split() == ["task", "repo", "rule", "remedy", "fix"]
    assert "x-1" in out


def test_scan_reports_a_repo_whose_tracker_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo(tmp_path, "r")

    def broken(args: Sequence[str], cwd: Path) -> str:
        message = f"bd {args[0]} failed in {cwd.name}"
        raise RuntimeError(message)

    assert main(["lint", "scan", "--json"], runner=broken, cwd=root, workspaces=tmp_path) == 2
    assert "failed in r" in capsys.readouterr().err


def test_queue_lists_proposed_tasks_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo(tmp_path, "r")
    assert main(["queue", "--json"], runner=FakeBd({root: [BAD, OWNED]}), cwd=root, workspaces=tmp_path) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [(r["repo"], r["task"], r["title"]) for r in rows] == [("r", "x-1", "Bad")]
    assert rows[0]["findings"] > 0


def _fill(text: str) -> str:
    def value(match: re.Match[str]) -> str:
        return "2026-12-02" if "YYYY" in match.group(0) else "x"

    return re.sub(r"<[^>]+>", value, text)


@pytest.mark.parametrize("kind", ["feature", "bug"])
def test_a_filled_template_passes_the_linter(kind: str, tmp_path: Path) -> None:
    body = _fill(template(kind))
    task = parse_task({"id": "t-1", "title": "T", "description": body, "labels": [], "status": "open"})
    assert lint(task, "r", lambda _: True) == []


def test_template_prints_the_body_and_rejects_an_unknown_kind(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["template", "feature"]) == 0
    assert capsys.readouterr().out.startswith("## Why")
    with pytest.raises(SystemExit):
        main(["template", "nonsense"])


@pytest.mark.parametrize("argv", [["--help"], ["lint", "--help"], ["template", "--help"], ["queue", "--help"]])
def test_help_answers_and_changes_nothing(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(argv)
    assert stopped.value.code == 0
    assert "usage:" in capsys.readouterr().out


def test_an_unknown_flag_exits_2() -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["queue", "--nope"])
    assert stopped.value.code == 2


def test_the_help_tree_is_documented() -> None:
    assert_help_tree(build_cli().parser(prog="task-spec"))
