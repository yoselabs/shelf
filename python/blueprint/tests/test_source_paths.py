from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

from blueprint import apply, escape_ledger

if TYPE_CHECKING:
    from blueprint.tally import Row
    from blueprint.testing import Repo

_TODAY = date(2026, 12, 30)
_ROW = "stack.inline-escapes"
_RECORD = ".config/source-paths.json"


def _base(repo: Repo) -> None:
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")


def _row(repo: Repo) -> Row:
    return next(row for row in run(repo.root, concern="stack", env=repo.env, today=_TODAY).rows if row.id == _ROW)


@pytest.mark.parametrize("folder", ["testdata", "src/testdata", "__snapshots__", "src/__snapshots__"])
@pytest.mark.parametrize("name", ["runtime.py", "runtime.ts", "runtime.sh", "run", "run.command"])
def test_new_runtime_code_cannot_hide_in_data_folders(repo: Repo, folder: str, name: str) -> None:
    repo.write("README.md", "app\n")
    _base(repo)
    path = f"{folder}/{name}"
    if name == "run.command":
        repo.write_executable(path, "#!/usr/bin/env python3\nvalue = unknown\n")
    else:
        repo.write(path, "#!/usr/bin/env python3\nvalue = unknown\n")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert path in row.evidence
    assert not apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied


@pytest.mark.parametrize("shape", ["file", "directory", "dangling", "executable"])
def test_new_source_links_cannot_hide_a_planted_violation(repo: Repo, shape: str) -> None:
    repo.write("README.md", "app\n")
    _base(repo)
    outside = repo.root.parent / "outside"
    outside.mkdir()
    target = outside / "bad.py"
    target.write_text("#!/usr/bin/env python3\nvalue: int = 'wrong'\n", encoding="utf-8")
    if shape == "executable":
        target.chmod(0o755)
    path = "src.py" if shape == "file" else "run.command" if shape == "executable" else "src"
    (repo.root / path).symlink_to(target if shape in {"file", "executable"} else outside if shape == "directory" else outside / "missing")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert path in row.evidence
    assert escape_ledger.command(repo.root, _TODAY, lock_it=True)[0] == 1


@pytest.mark.parametrize("shape", ["folder", "link", "spelled-link"])
def test_apply_freezes_only_comparison_base_paths_once_and_lists_them(repo: Repo, shape: str) -> None:
    path = "testdata/runtime.py" if shape == "folder" else "src.py"
    repo.write("data.txt", "value: int = 'wrong'\n")
    if shape == "folder":
        repo.write(path, "value: int = 'wrong'\n")
    else:
        (repo.root / path).symlink_to("./data.txt" if shape == "spelled-link" else "data.txt")
    _base(repo)
    assert _row(repo).verdict is Verdict.FAILING
    preview = apply.apply(repo.root, _ROW, yes=False, env=repo.env)
    assert path in preview.diff
    result = apply.apply(repo.root, _ROW, yes=True, env=repo.env)
    assert result.applied, result.message
    assert path in result.diff
    assert _row(repo).verdict is Verdict.PASSING
    record = json.loads((repo.root / _RECORD).read_text(encoding="utf-8"))
    assert len(record) == 1
    assert not apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    repo.write("testdata/new.py", "value = unknown\n")
    assert _row(repo).verdict is Verdict.FAILING
    assert escape_ledger.command(repo.root, _TODAY, lock_it=True)[0] == 1
    (repo.root / "testdata/new.py").unlink()
    (repo.root / path).unlink()
    assert _row(repo).verdict is Verdict.FAILING
    assert escape_ledger.command(repo.root, _TODAY, lock_it=True)[0] == 0
    assert json.loads((repo.root / _RECORD).read_text(encoding="utf-8")) == {}


def test_an_adopted_link_cannot_be_redirected_or_replaced_by_a_forged_record(repo: Repo) -> None:
    repo.write("old.txt", "value = unknown\n")
    (repo.root / "src.py").symlink_to("old.txt")
    _base(repo)
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    (repo.root / "src.py").unlink()
    (repo.root / "src.py").symlink_to("new.py")
    assert escape_ledger.command(repo.root, _TODAY, lock_it=True)[0] == 1
    (repo.root / _RECORD).unlink()
    assert not apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied


def test_real_snapshots_data_and_conventional_samples_stay_exempt(repo: Repo) -> None:
    repo.write("README.md", "app\n")
    _base(repo)
    for path in ("testdata/data.json", "__snapshots__/app.test.ts.snap", "tests/fixtures/sample.py", "evals/a/fixtures/sample.ts"):
        repo.write(path, "sample\n")
    repo.write_executable("testdata/executable.json", "{}\n")
    assert _row(repo).verdict is Verdict.PASSING
