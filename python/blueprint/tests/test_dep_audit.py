import json
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from blueprint import dep_audit

TODAY = date(2026, 11, 26)


def entry(package="p", version="1.0", ids=("A-1",), until=date(2026, 12, 26), reason="not triaged"):
    return {"package": package, "version": version, "ids": list(ids), "until": until, "reason": reason}


def test_advisories_reads_the_ids_per_package_and_skips_clean_packages():
    report: dict[str, object] = {
        "dependencies": [
            {"name": "p", "version": "1.0", "vulns": [{"id": "A-1"}, {"id": "A-2"}]},
            {"name": "q", "version": "2", "vulns": []},
        ]
    }
    assert dep_audit.advisories(report) == {("p", "1.0"): {"A-1", "A-2"}}


def test_an_advisory_nothing_allows_fails_and_names_its_ids():
    out = dep_audit.problems({("p", "1.0"): {"A-1", "A-2"}}, [], TODAY)
    assert out == ["p 1.0: 2 known vulnerabilities, none allowed: A-1, A-2"]


def test_an_exception_with_a_reason_and_a_future_date_allows_its_ids():
    assert dep_audit.problems({("p", "1.0"): {"A-1"}}, [entry()], TODAY) == []


def test_an_expired_exception_allows_nothing_and_is_named():
    out = dep_audit.problems({("p", "1.0"): {"A-1"}}, [entry(until=date(2026, 11, 25))], TODAY)
    assert any("ran out on 2026-11-25" in line for line in out)
    assert any("none allowed: A-1" in line for line in out)


def test_the_last_day_still_counts():
    assert dep_audit.problems({("p", "1.0"): {"A-1"}}, [entry(until=TODAY)], TODAY) == []


def test_an_id_the_exception_does_not_name_still_fails():
    out = dep_audit.problems({("p", "1.0"): {"A-1", "A-2"}}, [entry(ids=("A-1",))], TODAY)
    assert out == ["p 1.0: 1 known vulnerabilities, none allowed: A-2"]


def test_an_exception_for_an_advisory_no_longer_reported_must_be_deleted():
    out = dep_audit.problems({}, [entry()], TODAY)
    assert out == ["p 1.0: A-1 no longer reported; delete them from the exception"]


def test_an_exception_without_a_reason_fails():
    out = dep_audit.problems({("p", "1.0"): {"A-1"}}, [entry(reason="  ")], TODAY)
    assert "p 1.0: an exception needs a reason" in out


def test_help_exits_zero_and_prints_usage():
    done = subprocess.run(
        [sys.executable, "-I", "-m", "blueprint.dep_audit", "--help"], capture_output=True, text=True, check=False, timeout=60
    )
    assert done.returncode == 0
    assert "usage" in done.stdout


def test_an_audit_that_could_not_ask_passes_but_marks_the_gate_unjudged(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.setattr(dep_audit, "audit", lambda _repo: dep_audit.Offline("no network"))
    assert dep_audit.main(["--repo", str(tmp_path), "--exceptions", str(tmp_path / "none.toml")]) == 0
    assert (tmp_path / ".git" / "gate-unjudged").is_file()


def test_an_exception_without_an_until_date_fails():
    bare = {k: v for k, v in entry().items() if k != "until"}
    out = dep_audit.problems({("p", "1.0"): {"A-1"}}, [bare], TODAY)
    assert "p 1.0: an exception needs an until date" in out
    assert any("none allowed: A-1" in line for line in out)


REPORT = {"dependencies": [{"name": "p", "version": "1.0", "vulns": [{"id": "A-1"}]}]}


def fake_uv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, run: str) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    uv = bin_dir / "uv"
    uv.write_text(f'#!/bin/sh\nif [ "$1" = export ]; then echo "p==1.0"; exit 0; fi\n{run}\n', encoding="utf-8")
    uv.chmod(0o755)
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("git", "sh", "env"):
        found = shutil.which(name)
        assert found, f"no {name} on PATH: this test needs it"
        (tools / name).symlink_to(found)
    monkeypatch.setenv("PATH", os.pathsep.join([str(bin_dir), str(tools)]))


def test_a_repo_with_an_unallowed_advisory_fails_and_the_same_with_an_exception_passes(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    (repo / ".config/dep-audit").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    fake_uv(tmp_path, monkeypatch, run=f"echo '{json.dumps(REPORT)}'")
    today = ["--today", "2026-11-26"]
    assert dep_audit.main(["--repo", str(repo), *today]) == 1
    assert "p 1.0: 1 known vulnerabilities, none allowed: A-1" in capsys.readouterr().err
    exceptions = repo / ".config/dep-audit/exceptions.toml"
    exceptions.write_text(
        '[[exception]]\npackage = "p"\nversion = "1.0"\nids = ["A-1"]\nreason = "triage"\nuntil = 2026-12-26\n', encoding="utf-8"
    )
    assert dep_audit.main(["--repo", str(repo), *today]) == 0
    assert dep_audit.main(["--repo", str(repo), "--today", "2026-12-27"]) == 1


def test_a_pip_audit_that_is_not_installed_is_exit_two_not_the_offline_pass(tmp_path, monkeypatch, capsys):
    subprocess.run(["git", "init", "-q", str(tmp_path / "r")], check=True)
    fake_uv(tmp_path, monkeypatch, run='echo "error: Failed to spawn: `pip-audit`" >&2; exit 2')
    assert dep_audit.main(["--repo", str(tmp_path / "r")]) == 2
    assert "pip-audit is not installed" in capsys.readouterr().err
    assert not (tmp_path / "r" / ".git" / "gate-unjudged").exists()


def test_a_stack_in_its_own_folder_reads_the_repositorys_exceptions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    (repo / ".config/dep-audit").mkdir(parents=True)
    (repo / "python").mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    fake_uv(tmp_path, monkeypatch, run=f"echo '{json.dumps(REPORT)}'")
    (repo / ".config/dep-audit/exceptions.toml").write_text(
        '[[exception]]\npackage = "p"\nversion = "1.0"\nids = ["A-1"]\nreason = "triage"\nuntil = 2026-12-26\n', encoding="utf-8"
    )
    assert dep_audit.main(["--repo", str(repo / "python"), "--today", "2026-11-26"]) == 0
