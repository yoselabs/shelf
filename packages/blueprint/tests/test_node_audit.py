"""The node dependency audit: an advisory at or above the floor fails unless an exception allows it until a date.

The report is a real `pnpm audit --json` of lodash 4.17.15 and minimist 1.2.5 (tests/fixtures/pnpm-audit-report.json); `pnpm` is a fake
on PATH in the tests of `main`, so none of them reaches a registry.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from blueprint import node_audit

REPORT = json.loads((Path(__file__).parent / "fixtures" / "pnpm-audit-report.json").read_text(encoding="utf-8"))
TODAY = date(2026, 12, 9)
MINIMIST = "GHSA-xvch-5gv4-984h"
LODASH_MODERATE = {"GHSA-29mw-wpgm-hmr9", "GHSA-xxjr-mmjv-4gpg"}
LODASH_HIGH = {"GHSA-35jh-r3h4-6jhm", "GHSA-p6mc-m468-83gw", "GHSA-r5fr-rjxr-66jc"}


def test_advisories_are_the_ghsa_ids_per_package_and_version() -> None:
    found = node_audit.advisories(REPORT, "low")
    assert found[("minimist", "1.2.5")] == {MINIMIST}
    assert found[("lodash", "4.17.15")] == LODASH_MODERATE | LODASH_HIGH


@pytest.mark.parametrize(
    ("floor", "lodash"),
    [("low", LODASH_MODERATE | LODASH_HIGH), ("moderate", LODASH_MODERATE | LODASH_HIGH), ("high", LODASH_HIGH), ("critical", set())],
)
def test_an_advisory_below_the_floor_is_not_reported(floor: str, lodash: set[str]) -> None:
    found = node_audit.advisories(REPORT, floor)
    assert found.get(("lodash", "4.17.15"), set()) == lodash
    assert ("minimist", "1.2.5") in found  # critical clears every floor


def test_a_low_advisory_clears_a_moderate_floor_but_not_a_low_one() -> None:
    report: dict[str, object] = copy.deepcopy(REPORT)
    report["advisories"] = {
        **REPORT["advisories"],
        "1": {
            "github_advisory_id": "GHSA-low",
            "module_name": "tiny",
            "severity": "low",
            "findings": [{"version": "1.0.0"}],
        },
    }
    assert ("tiny", "1.0.0") not in node_audit.advisories(report, "moderate")
    assert node_audit.advisories(report, "low")[("tiny", "1.0.0")] == {"GHSA-low"}


def test_a_severity_it_does_not_know_is_never_skipped() -> None:
    advisory = {"github_advisory_id": "GHSA-x", "module_name": "p", "severity": "catastrophic", "findings": [{"version": "1"}]}
    report: dict[str, object] = {"advisories": {"1": advisory}}
    assert node_audit.advisories(report, "critical") == {("p", "1"): {"GHSA-x"}}


# The audit through main(): `pnpm` is a fake on PATH.
def fake_pnpm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, run: str) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    pnpm = bin_dir / "pnpm"
    pnpm.write_text(f"#!/bin/sh\n{run}\n", encoding="utf-8")
    pnpm.chmod(0o755)
    tools = tmp_path / "tools"  # the real tools the audit runs beside the fake `pnpm`, linked so no host layout is assumed
    tools.mkdir()
    for name in ("git", "sh", "env", "cat"):
        found = shutil.which(name)
        assert found, f"no {name} on PATH: this test needs it"
        (tools / name).symlink_to(found)
    monkeypatch.setenv("PATH", os.pathsep.join([str(bin_dir), str(tools)]))


def served_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repo whose `ui/` folder `pnpm audit --json` answers with the fixture report (exit 1, as pnpm does on any advisory)."""
    repo = tmp_path / "repo"
    (repo / "ui").mkdir(parents=True)
    (repo / ".config/dep-audit").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    fixture = Path(__file__).parent / "fixtures" / "pnpm-audit-report.json"
    fake_pnpm(tmp_path, monkeypatch, run=f'[ "$1 $2" = "audit --json" ] || exit 9\ncat "{fixture}"\nexit 1')
    return repo


def exceptions(repo: Path, text: str) -> None:
    (repo / ".config/dep-audit/node.toml").write_text(text, encoding="utf-8")


ALLOW_ALL = (
    '[[exception]]\npackage = "minimist"\nversion = "1.2.5"\nids = ["GHSA-xvch-5gv4-984h"]\nreason = "dev only"\nuntil = 2026-12-31\n'
    '[[exception]]\npackage = "lodash"\nversion = "4.17.15"\nids = ["GHSA-29mw-wpgm-hmr9", "GHSA-xxjr-mmjv-4gpg", "GHSA-35jh-r3h4-6jhm", '
    '"GHSA-p6mc-m468-83gw", "GHSA-r5fr-rjxr-66jc"]\nreason = "dev only"\nuntil = 2026-12-31\n'
)


def run_main(repo: Path, *extra: str) -> int:
    return node_audit.main(["--repo", str(repo), "--folder", str(repo / "ui"), "--today", "2026-12-09", *extra])


def test_a_lockfile_with_known_advisories_fails_and_names_them(tmp_path, monkeypatch, capsys):
    repo = served_report(tmp_path, monkeypatch)
    assert run_main(repo) == 1
    err = capsys.readouterr().err
    assert "minimist 1.2.5: 1 known vulnerabilities, none allowed: GHSA-xvch-5gv4-984h" in err
    assert "lodash 4.17.15: 5 known vulnerabilities, none allowed:" in err


def test_the_same_report_with_reasoned_dated_exceptions_passes(tmp_path, monkeypatch):
    repo = served_report(tmp_path, monkeypatch)
    exceptions(repo, ALLOW_ALL)
    assert run_main(repo) == 0


def test_an_expired_exception_fails_and_says_when_it_ran_out(tmp_path, monkeypatch, capsys):
    repo = served_report(tmp_path, monkeypatch)
    exceptions(repo, ALLOW_ALL)
    assert node_audit.main(["--repo", str(repo), "--folder", str(repo / "ui"), "--today", "2027-01-01"]) == 1
    assert "the exception ran out on 2026-12-31" in capsys.readouterr().err


def test_an_exception_with_no_reason_or_no_until_fails(tmp_path, monkeypatch, capsys):
    repo = served_report(tmp_path, monkeypatch)
    exceptions(repo, ALLOW_ALL.replace('reason = "dev only"', 'reason = ""').replace("until = 2026-12-31\n", ""))
    assert run_main(repo) == 1
    err = capsys.readouterr().err
    assert "an exception needs a reason" in err
    assert "an exception needs an until date" in err


def test_the_floor_in_the_exceptions_file_lets_lower_advisories_through(tmp_path, monkeypatch):
    repo = served_report(tmp_path, monkeypatch)
    exceptions(
        repo,
        'level = "critical"\n[[exception]]\npackage = "minimist"\nversion = "1.2.5"\nids = ["GHSA-xvch-5gv4-984h"]\n'
        'reason = "dev only"\nuntil = 2026-12-31\n',
    )
    assert run_main(repo) == 0  # lodash is high at most; minimist, the critical one, is allowed


def test_the_default_floor_is_moderate(tmp_path, monkeypatch, capsys):
    repo = served_report(tmp_path, monkeypatch)
    assert run_main(repo) == 1
    assert "moderate" in capsys.readouterr().err  # the failing line states the floor it judged by


def test_an_unknown_floor_is_refused(tmp_path, monkeypatch, capsys):
    repo = served_report(tmp_path, monkeypatch)
    exceptions(repo, 'level = "severe"\n')
    assert run_main(repo) == 2
    assert "level" in capsys.readouterr().err


def test_an_exception_for_an_advisory_no_longer_reported_must_be_deleted(tmp_path, monkeypatch, capsys):
    repo = served_report(tmp_path, monkeypatch)
    exceptions(repo, ALLOW_ALL + '[[exception]]\npackage = "gone"\nversion = "1"\nids = ["GHSA-gone"]\nreason = "r"\nuntil = 2026-12-31\n')
    assert run_main(repo) == 1
    assert "gone 1: GHSA-gone no longer reported; delete them from the exception" in capsys.readouterr().err


def test_a_registry_that_cannot_be_asked_passes_but_marks_the_gate_unjudged(tmp_path, monkeypatch, capsys):
    """Offline passes the step, as python's does, but the tree must not be recorded green: the verdict depends on the network."""
    repo = tmp_path / "repo"
    (repo / "ui").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    fake_pnpm(tmp_path, monkeypatch, run="echo ' ERR_PNPM_AUDIT_BAD_RESPONSE: connection refused' >&2; exit 1")
    assert run_main(repo) == 0
    assert "offline" in capsys.readouterr().err
    assert (repo / ".git" / "gate-unjudged").is_file()  # gate_runner.state.UNJUDGED


def test_a_pnpm_that_is_not_installed_is_exit_two_not_the_offline_pass(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    (repo / "ui").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    fake_pnpm(tmp_path, monkeypatch, run="exit 0")
    (tmp_path / "bin" / "pnpm").unlink()
    assert run_main(repo) == 2
    assert "pnpm is not installed" in capsys.readouterr().err
    assert not (repo / ".git" / "gate-unjudged").exists()


def test_a_clean_report_passes(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "ui").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    fake_pnpm(tmp_path, monkeypatch, run='echo \'{"advisories": {}, "metadata": {}}\'')
    assert run_main(repo) == 0


def test_help_exits_zero_and_prints_usage() -> None:
    cmd = [sys.executable, "-I", "-m", "blueprint.node_audit", "--help"]
    done = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=60)
    assert done.returncode == 0
    assert "usage" in done.stdout
