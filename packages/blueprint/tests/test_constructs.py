from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint import constructs, escape_ledger
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_TODAY = date(2026, 12, 25)
_ID = "stack.inline-escapes"
_BROAD = "try:\n    pass\nexcept Exception:\n    pass\n"


@pytest.mark.parametrize(
    ("path", "text", "found"),
    [
        ("a.py", _BROAD, ["broad-except"]),
        ("a.py", "try:\n    pass\nexcept:\n    pass\n", ["broad-except"]),
        ("a.py", "try:\n    pass\nexcept (ValueError, BaseException):\n    pass\n", ["broad-except"]),
        ("a.py", "try:\n    pass\nexcept ValueError:\n    pass\n", []),
        ("a.py", "import contextlib\nwith contextlib.suppress(Exception):\n    pass\n", ["suppress-broad"]),
        ("a.py", "from contextlib import suppress as s\nwith s(BaseException):\n    pass\n", ["suppress-broad"]),
        ("a.py", "from contextlib import suppress\nwith suppress(OSError):\n    pass\n", []),
        ("a.py", "from typing import cast\nx = cast(int, 1)\n", ["cast"]),
        ("a.py", "import typing as t\nx = t.cast(int, 1)\n", ["cast"]),
        ("a.py", "def cast(x):\n    return x\ncast(1)\n", []),
        ("a.py", "from typing import Any\ndef f(a: Any) -> 'list[Any]': ...\n", ["any", "any"]),
        ("a.py", "import typing\nx: typing.Any = 1\n", ["any"]),
        ("a.py", "x = 'Any'\n", []),
        ("tests/test_a.py", "import pytest\n@pytest.mark.skip\ndef test_a(): ...\n", ["test-skip"]),
        ("tests/test_a.py", "import pytest\n@pytest.mark.skipif(True, reason='r')\ndef test_a(): ...\n", ["test-skip"]),
        (
            "tests/test_a.py",
            "import pytest\ndef test_a():\n    pytest.skip('r')\nm = pytest.importorskip('m')\n",
            ["test-skip", "test-skip"],
        ),
        ("tests/test_a.py", "import pytest\npytestmark = pytest.mark.xfail\n", ["test-xfail"]),
        ("tests/test_a.py", "from pytest import mark\n@mark.xfail(reason='r')\ndef test_a(): ...\n", ["test-xfail"]),
        ("tests/test_a.py", "import mine.core\ndef test_a(monkeypatch):\n    monkeypatch.setattr(mine.core, 'f', 1)\n", ["patch-own"]),
        ("tests/test_a.py", "from mine import core\ndef test_a(monkeypatch):\n    monkeypatch.setattr(core, 'f', 1)\n", ["patch-own"]),
        ("tests/test_a.py", "def test_a(monkeypatch):\n    monkeypatch.setattr('mine.core.f', 1)\n", ["patch-own"]),
        ("tests/test_a.py", "from unittest.mock import patch\n@patch('mine.core.f')\ndef test_a(f): ...\n", ["patch-own"]),
        ("tests/test_a.py", "from unittest import mock\nfrom mine import core\np = mock.patch.object(core, 'f')\n", ["patch-own"]),
        (
            "tests/test_a.py",
            "import os\ndef test_a(monkeypatch):\n    monkeypatch.setattr(os, 'getcwd', 1)\n    monkeypatch.setenv('A', '1')\n",
            [],
        ),
        ("src/mine/a.py", "import mine.core\ndef f(monkeypatch):\n    monkeypatch.setattr(mine.core, 'f', 1)\n", []),
    ],
)
def test_what_counts(path: str, text: str, found: list[str]) -> None:
    assert sorted(constructs.rules(path, text, frozenset({"mine"}))) == sorted(found)


def _based(repo: Repo, files: dict[str, str]) -> None:
    for path, text in files.items():
        repo.write(path, text)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("checkout", "-q", "-b", "work")


def _row(repo: Repo):
    return next(r for r in run(repo.root, env=repo.env, today=_TODAY).rows if r.id == _ID)


def _lock(repo: Repo) -> int:
    return escape_ledger.command(repo.root, _TODAY, lock_it=True)[0]


def test_what_the_base_held_is_frozen_and_one_more_fails(repo: Repo) -> None:
    _based(repo, {"a.py": _BROAD})
    assert _row(repo).verdict is Verdict.FAILING, "not recorded yet"
    assert _lock(repo) == 0
    assert (repo.root / constructs.RECORD).is_file()
    assert _row(repo).verdict is Verdict.PASSING
    repo.write("a.py", _BROAD + _BROAD)
    assert "broad-except" in _row(repo).evidence
    assert _lock(repo) == 1, "the record only shrinks"


def test_a_construct_added_on_the_branch_is_never_baselined(repo: Repo) -> None:
    _based(repo, {"a.py": "x = 1\n"})
    repo.write("a.py", _BROAD)
    assert _lock(repo) == 1


def test_a_hand_grown_record_fails(repo: Repo) -> None:
    _based(repo, {"a.py": _BROAD, constructs.RECORD: '{"broad-except a.py": 1}\n'})
    repo.write("a.py", _BROAD + _BROAD)
    repo.write(constructs.RECORD, '{"broad-except a.py": 2}\n')
    assert _row(repo).verdict is Verdict.FAILING


def test_a_removed_construct_must_be_locked_lower(repo: Repo) -> None:
    _based(repo, {"a.py": _BROAD, constructs.RECORD: '{"broad-except a.py": 1}\n'})
    repo.write("a.py", "x = 1\n")
    assert _row(repo).verdict is Verdict.FAILING
    assert _lock(repo) == 0
    assert _row(repo).verdict is Verdict.PASSING


def test_the_owners_approval_covers_one_construct_in_one_file(repo: Repo) -> None:
    _based(repo, {"a.py": "x = 1\n"})
    repo.write("a.py", _BROAD)
    repo.write(
        ".config/blueprint.toml",
        '[[approval]]\nrule = "broad-except"\nfile = "a.py"\ncount = 1\nreason = "r"\ndecided_by = "owner"\nconfirmed_on = 2026-12-25\n',
    )
    assert _lock(repo) == 0
    assert _row(repo).verdict is Verdict.PASSING


def test_a_file_this_python_cannot_parse_is_counted_by_the_repos_own_python(repo: Repo) -> None:
    newer = "lazy from pathlib import Path\n\ntry:\n    pass\nexcept Exception:\n    pass\n"
    repo.write(".python-version", "3.15\n")
    repo.write("a.py", newer)
    assert constructs.measure(repo.root) == {("broad-except", "a.py"): 1}


@pytest.mark.parametrize("pin", ["3.15\n", ""])
def test_a_file_no_python_parses_is_an_error_and_never_counts_zero(repo: Repo, pin: str) -> None:
    repo.write(".python-version", pin)
    repo.write("a.py", "except Exception:\n")
    with pytest.raises(ValueError, match=r"a\.py"):
        constructs.measure(repo.root)
