from __future__ import annotations

import re
import tomllib
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.testing import run_cli, run_exception_cli

from blueprint import approvals

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path

    from blueprint.testing import Repo

_STATE = ".config/blueprint.toml"
_ALLOW = ".config/hidden-files/allow.toml"
_TODAY = date(2026, 12, 28)
_KINDS = [
    ("override", ["stack.example", "--expires", "2027-01-15"]),
    ("waiver", ["gate.hooks-recipe", "--until", "2027-01-15"]),
    ("allow", ["generated/*", "--until", "2027-01-15"]),
    ("approval", ["broad-except", "--file", "a.py", "--count", "1"]),
]


def _exception_cli(root: Path, *words: str) -> subprocess.CompletedProcess[str]:
    return run_exception_cli(root, words, _TODAY)


def _exception_id(output: str) -> str:
    found = re.search(r"\b[0-9a-f]{12}\b", output)
    assert found is not None, output
    return found.group()


@pytest.mark.parametrize(("kind", "words"), _KINDS)
def test_exception_is_added_asked_confirmed_and_removed_by_commands(repo: Repo, kind: str, words: list[str]) -> None:
    repo.write(_STATE, "# keep this byte for byte\r\n[settings]\r\nbeads = false\r\n")
    before = (repo.root / _STATE).read_bytes()
    added = _exception_cli(repo.root, "add", kind, *words, "--reason", "upstream gap")
    assert added.returncode == 0, added.stderr
    identifier = _exception_id(added.stdout)
    assert "Ask the owner" in added.stdout
    assert "upstream gap" in added.stdout
    listing = _exception_cli(repo.root, "list")
    assert identifier in listing.stdout
    assert "waiting for the owner" in listing.stdout
    target = repo.root / (_ALLOW if kind == "allow" else _STATE)
    pending = target.read_bytes()
    assert b'decided_by = "agent"' in pending
    assert b"confirmed_on" not in pending
    assert b"said" not in pending
    assert _exception_cli(repo.root, "yes", identifier, "--said", "Yes, allow the upstream gap").returncode == 0
    accepted = target.read_bytes()
    assert b'said = "Yes, allow the upstream gap"' in accepted
    assert b"confirmed_on = 2026-12-28" in accepted
    listing = _exception_cli(repo.root, "list")
    assert identifier in listing.stdout
    assert "accepted" in listing.stdout
    assert _exception_cli(repo.root, "no", identifier).returncode == 0
    assert identifier not in _exception_cli(repo.root, "list").stdout
    assert (repo.root / _STATE).read_bytes().startswith(before)


def test_an_approval_expires_after_its_last_valid_day(repo: Repo) -> None:
    added = _exception_cli(repo.root, "add", "approval", "rule", "--file", "a.py", "--until", "2026-12-29", "--reason", "upstream gap")
    assert added.returncode == 0, added.stderr
    assert _exception_cli(repo.root, "yes", _exception_id(added.stdout), "--said", "Yes, until December 29").returncode == 0
    assert approvals.granted(repo.root, date(2026, 12, 29)) == {("rule", "a.py"): 1}
    assert approvals.granted(repo.root, date(2026, 12, 30)) == {}


@pytest.mark.parametrize(
    "words",
    [[], ["list"], ["add"], ["add", "override"], ["add", "waiver"], ["add", "allow"], ["add", "approval"], ["yes"], ["no"]],
)
def test_exception_help_writes_nothing_and_unknown_flags_are_refused(tmp_path: Path, words: list[str]) -> None:
    helped = run_cli(["exception", *words, "--help"])
    assert helped.returncode == 0
    assert "usage:" in helped.stdout
    assert _exception_cli(tmp_path, *words, "--unknown-flag").returncode == 2
    assert not tuple(tmp_path.iterdir())


@pytest.mark.parametrize(
    "words",
    [
        ["override", "stack.x"],
        ["override", "detection", "--expires", "2027-01-01"],
        ["override", "stack.x", "--expires", "yesterday"],
        ["override", "stack.x", "--expires", "2026-01-01"],
        ["override", "layout.exceptions-confirmed", "--expires", "2027-01-01"],
        ["waiver", "gate.hooks-recipe", "--until", "2027-06-01"],
        ["waiver", "gate.hooks-recipe", "--until", "2026-01-01"],
        ["waiver", "stack.unknown", "--until", "2027-01-01"],
        ["approval", "*", "--file", "a.py"],
        ["approval", "rule", "--file", "src/"],
        ["approval", "rule", "--file", "."],
        ["approval", "rule", "--file", "a.py", "--count", "0"],
        ["approval", "rule", "--file", "a.py", "--until", "yesterday"],
        ["approval", "rule", "--file", "a.py", "--until", "2026-01-01"],
    ],
)
def test_invalid_exception_is_refused_before_writing(repo: Repo, words: list[str]) -> None:
    path = repo.write(_STATE, "# untouched\n")
    refused = _exception_cli(repo.root, "add", *words, "--reason", "gap")
    assert refused.returncode == 2
    assert refused.stderr
    assert path.read_bytes() == b"# untouched\n"


def test_blank_reason_and_blank_owner_words_are_refused(repo: Repo) -> None:
    words = ["add", "approval", "broad-except", "--file", "a.py"]
    assert _exception_cli(repo.root, *words).returncode == 2
    assert _exception_cli(repo.root, *words, "--reason", "  ").returncode == 2
    added = _exception_cli(repo.root, *words, "--reason", "gap")
    identifier = _exception_id(added.stdout)
    before = (repo.root / _STATE).read_bytes()
    assert _exception_cli(repo.root, "yes", identifier, "--said", "  ").returncode == 2
    assert _exception_cli(repo.root, "yes", identifier, "missing", "--said", "yes").returncode == 2
    assert _exception_cli(repo.root, "no", identifier, "missing").returncode == 2
    assert (repo.root / _STATE).read_bytes() == before


@pytest.mark.parametrize("location", ["blueprint.toml", "docs/blueprint/blueprint.toml", "pyproject.toml"])
def test_existing_record_is_edited_where_it_lives(repo: Repo, location: str) -> None:
    text = (
        '# before\r\n[[tool.blueprint.waivers]]\r\nid = "stack.x"\r\nreason = "gap" # keep\r\n'
        "since = 2026-12-28\r\nuntil = 2027-01-01\r\n# after\r\n"
    )
    path = repo.write(location, text)
    before = path.read_bytes()
    identifier = _exception_id(_exception_cli(repo.root, "list").stdout)
    assert _exception_cli(repo.root, "yes", identifier, "--said", "yes").returncode == 0
    assert b'reason = "gap" # keep\r\n' in path.read_bytes()
    assert path.read_bytes().endswith(b"# after\r\n")
    assert not (repo.root / _STATE).exists()
    assert _exception_cli(repo.root, "no", identifier).returncode == 0
    assert path.read_bytes() == b"# before\r\n # keep\r\n# after\r\n"
    assert before != path.read_bytes()


def test_new_waiver_uses_the_existing_manifest_location(repo: Repo) -> None:
    path = repo.write(
        "pyproject.toml",
        '[[tool.blueprint.waivers]]\nid = "gate.hooks-recipe"\nreason = "first"\nsince = 2026-12-28\nuntil = 2027-01-01\n',
    )
    before = path.read_bytes()
    added = _exception_cli(
        repo.root,
        "add",
        "waiver",
        "layout.service-structure",
        "--until",
        "2027-01-15",
        "--reason",
        "gap",
    )
    assert added.returncode == 0, added.stderr
    assert path.read_bytes().startswith(before)
    assert len(tomllib.loads(path.read_text())["tool"]["blueprint"]["waivers"]) == 2
    assert not (repo.root / _STATE).exists()


@pytest.mark.parametrize(
    "entry",
    [
        '[allow]\n"gen/*" = { reason = "gap" } # keep\n',
        '[allow."gen/*"]\nreason = "gap" # keep\n',
        'allow."gen/*".reason = "gap" # keep\n',
        '[allow]\n"gen/*" = "gap" # keep\n',
    ],
)
def test_hidden_allow_spellings_keep_unrelated_bytes(repo: Repo, entry: str) -> None:
    path = repo.write(_ALLOW, "# before\n" + entry + '# after\n[other]\nx = "same"\n')
    identifier = _exception_id(_exception_cli(repo.root, "list").stdout)
    result = _exception_cli(repo.root, "yes", identifier, "--said", 'yes "please"')
    assert result.returncode == 0, result.stderr
    data = tomllib.loads(path.read_text())
    assert data["allow"]["gen/*"]["said"] == 'yes "please"'
    assert "# keep\n" in path.read_text()
    assert path.read_text().endswith('# after\n[other]\nx = "same"\n')
    assert _exception_cli(repo.root, "no", identifier).returncode == 0
    assert path.read_text().endswith('# after\n[other]\nx = "same"\n')


def test_several_exceptions_can_be_confirmed_and_rejected_together(repo: Repo) -> None:
    ids = [_exception_id(_exception_cli(repo.root, "add", kind, *words, "--reason", "gap").stdout) for kind, words in _KINDS]
    assert _exception_cli(repo.root, "yes", *ids, "--said", "yes to each").returncode == 0
    assert _exception_cli(repo.root, "list").stdout.count("accepted") == 4
    assert _exception_cli(repo.root, "no", *ids).returncode == 0
    assert _exception_cli(repo.root, "list").stdout == "No exceptions.\n"


@pytest.mark.parametrize(
    "contract",
    [
        '[[tool.importlinter.contracts]]\nname = "siblings"\ntype = "acyclic_siblings"\nancestors = ["app"]\n',
        '[tool.importlinter]\ncontracts = [{ name = "siblings", type = "acyclic_siblings", ancestors = ["app"] }]\n',
        '[tool.importlinter]\ncontracts = [{ name = "siblings", ignore_imports = ["app.c -> app.d",] }]\n',
    ],
)
def test_import_exception_writes_the_tool_setting_and_pending_approval(repo: Repo, contract: str) -> None:
    path = repo.write(
        "pyproject.toml",
        "# keep\n" + contract,
    )
    added = _exception_cli(
        repo.root,
        "add",
        "approval",
        "setting:importlinter.ignore-imports=app.a -> app.b",
        "--file",
        "pyproject.toml",
        "--contract",
        "siblings",
        "--reason",
        "temporary cycle",
    )
    assert added.returncode == 0, added.stderr
    assert "app.a -> app.b" in tomllib.loads(path.read_text())["tool"]["importlinter"]["contracts"][0]["ignore_imports"]
    identifier = _exception_id(added.stdout)
    assert _exception_cli(repo.root, "yes", identifier, "--said", "yes to the temporary cycle").returncode == 0
    assert path.read_text().startswith("# keep\n")
    if "app.c -> app.d" in contract:
        assert '"app.c -> app.d",' in path.read_text()


def test_inline_exceptions_keep_comments_and_support_multiple_deletions(repo: Repo) -> None:
    path = repo.write(
        "pyproject.toml",
        "# before\n[tool.blueprint]\nwaivers = [\n"
        ' { id = "stack.a", reason = "gap", since = 2026-12-28, until = 2027-01-01 }, # first\n'
        ' { id = "stack.b", reason = "gap", since = 2026-12-28, until = 2027-01-01 }, # second\n'
        "] # after\n",
    )
    listing = _exception_cli(repo.root, "list")
    ids = re.findall(r"(?m)^[0-9a-f]{12}", listing.stdout)
    assert len(ids) == 2, listing.stderr
    assert _exception_cli(repo.root, "yes", *ids, "--said", "yes to both").returncode == 0
    assert path.read_text().startswith("# before\n[tool.blueprint]\nwaivers = [\n")
    assert _exception_cli(repo.root, "no", *ids).returncode == 0
    assert "# first\n" in path.read_text()
    assert "# second\n" in path.read_text()
    assert path.read_text().endswith("] # after\n")
    assert tomllib.loads(path.read_text())["tool"]["blueprint"]["waivers"] == []


def test_inline_allow_map_is_edited_in_place(repo: Repo) -> None:
    path = repo.write(_ALLOW, 'allow = { "gen/*" = { reason = "gap" } } # keep\n')
    identifier = _exception_id(_exception_cli(repo.root, "list").stdout)
    assert _exception_cli(repo.root, "yes", identifier, "--said", "yes").returncode == 0
    assert tomllib.loads(path.read_text())["allow"]["gen/*"]["said"] == "yes"
    assert path.read_text().endswith(" } # keep\n")
    assert _exception_cli(repo.root, "no", identifier).returncode == 0
    assert tomllib.loads(path.read_text())["allow"] == {}


def test_removing_a_record_keeps_other_ids_stable(repo: Repo) -> None:
    first = _exception_id(_exception_cli(repo.root, "add", "approval", "rule-a", "--file", "a.py", "--reason", "gap").stdout)
    second = _exception_id(_exception_cli(repo.root, "add", "approval", "rule-b", "--file", "b.py", "--reason", "gap").stdout)
    assert _exception_cli(repo.root, "no", first).returncode == 0
    assert second in _exception_cli(repo.root, "list").stdout


@pytest.mark.parametrize("file", [".importlinter", "setup.cfg"])
def test_ini_import_exception_preserves_other_settings(repo: Repo, file: str) -> None:
    original = (
        "# before\r\n[importlinter]\r\nroot_package = app\r\n[importlinter:contract:siblings]\r\n"
        "name = siblings\r\ntype = acyclic_siblings\r\nancestors = app\r\n# after\r\n"
    )
    path = repo.write(file, original)
    added = _exception_cli(
        repo.root,
        "add",
        "approval",
        "setting:importlinter.ignore-imports=app.a -> app.b",
        "--file",
        file,
        "--contract",
        "siblings",
        "--reason",
        "gap",
    )
    assert added.returncode == 0, added.stderr
    assert path.read_bytes().startswith(original.encode())
    assert b"ignore_imports =\r\n    app.a -> app.b\r\n" in path.read_bytes()


def test_import_exception_refuses_a_missing_contract_without_writing(repo: Repo) -> None:
    path = repo.write("pyproject.toml", '[tool.importlinter]\nroot_package = "app"\n')
    before = path.read_bytes()
    result = _exception_cli(
        repo.root,
        "add",
        "approval",
        "setting:importlinter.ignore-imports=app.a -> app.b",
        "--file",
        "pyproject.toml",
        "--contract",
        "missing",
        "--reason",
        "gap",
    )
    assert result.returncode == 2
    assert path.read_bytes() == before
    assert not (repo.root / _STATE).exists()


@pytest.mark.parametrize("change", [("count = 1", "count = 2"), ("expires = 2027-01-15", "expires = 2027-02-15")])
def test_cli_confirmation_cannot_cover_a_later_widening(repo: Repo, change: tuple[str, str]) -> None:
    repo.write("seed", "base\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    kind, words = _KINDS[3 if change[0].startswith("count") else 0]
    identifier = _exception_id(_exception_cli(repo.root, "add", kind, *words, "--reason", "gap").stdout)
    assert _exception_cli(repo.root, "yes", identifier, "--said", "yes to this exception").returncode == 0
    repo.git("add", _STATE)
    assert run_cli(["gate", "guard"], cwd=repo.root).returncode == 0
    path = repo.root / _STATE
    path.write_bytes(path.read_bytes().replace(change[0].encode(), change[1].encode()))
    repo.git("add", _STATE)
    refused = run_cli(["gate", "guard"], cwd=repo.root)
    assert refused.returncode == 1
    assert "said" in refused.stderr
    assert "changed since the owner's yes" in _exception_cli(repo.root, "list").stdout
    assert _exception_cli(repo.root, "yes", identifier, "--said", "yes to the wider exception").returncode == 0
    repo.git("add", _STATE)
    assert run_cli(["gate", "guard"], cwd=repo.root).returncode == 0
