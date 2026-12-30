from __future__ import annotations

import re
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.dockerfile_safety import check_file, findings
from blueprint.dockerfile_stages import stages
from blueprint.recipes.check_dockerfile_pins import main
from blueprint.testing import run_exception_cli

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("user", ["", "USER root\n", "USER 0\n", "USER app\n", "USER 0:1000\n"])
def test_final_user_requires_a_numbered_non_root_user(tmp_path: Path, user: str) -> None:

    path = tmp_path / "Dockerfile"
    path.write_text("FROM scratch\n" + user)
    errors = check_file(path, "Dockerfile", set())
    assert len(errors) == 1
    assert "Dockerfile:" in errors[0]
    assert "dockerfile.final_user" in errors[0]
    assert "USER 1000" in errors[0]


def test_stage_user_and_healthcheck_are_inherited_but_targets_are_checked(tmp_path: Path) -> None:

    path = tmp_path / "Dockerfile"
    path.write_text("FROM scratch AS build\nFROM scratch AS base\nUSER 1000:1000\nHEALTHCHECK CMD true\nFROM base\n")
    assert check_file(path, "Dockerfile", set()) == []
    assert stages(path)[-1].healthcheck
    assert "stage build" in check_file(path, "Dockerfile", {"build"})[0]
    path.write_text(path.read_text() + "HEALTHCHECK NONE\nUSER 0\n")
    assert not stages(path)[-1].healthcheck
    assert check_file(path, "Dockerfile", set())


@pytest.mark.parametrize(
    "instruction",
    [
        "ARG API_TOKEN",
        "ENV PASSWORD=x",
        "ENV ACCESS_KEY x",
        "COPY .env /app/",
        'COPY ["id_rsa", "/app/"]',
        "COPY certs/private.pem /app/",
        "COPY config/*.key /app/",
    ],
)
def test_secret_inputs_name_the_line_and_buildkit_fix(tmp_path: Path, instruction: str) -> None:

    path = tmp_path / "Dockerfile"
    path.write_text("FROM scratch\nUSER 1000\n" + instruction + "\n")
    errors = check_file(path, "Dockerfile", set())
    assert len(errors) == 1
    assert "Dockerfile:3" in errors[0]
    assert "dockerfile.secrets" in errors[0]
    assert "secret mount" in errors[0]


def test_secret_mounts_and_examples_are_allowed(tmp_path: Path) -> None:

    path = tmp_path / "Dockerfile"
    path.write_text("FROM scratch\nUSER 1000\nRUN --mount=type=secret,id=token true\nCOPY .env.example /app/\nARG TOKENIZER_VERSION=1\n")
    assert check_file(path, "Dockerfile", set()) == []


def test_owner_override_excuses_only_the_named_rule_and_path(tmp_path: Path) -> None:

    (tmp_path / "Dockerfile").write_text("FROM scratch\nARG TOKEN\n")
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config/blueprint.toml").write_text(
        '[[override]]\nid = "dockerfile.final_user"\nscope = "Dockerfile"\nreason = "owner accepts"\n'
        'expires = 2099-01-01\ndecided_by = "owner"\nconfirmed_on = 2026-12-30\n'
    )
    errors = findings(tmp_path, ["Dockerfile"], {})
    assert len(errors) == 1
    assert "dockerfile.secrets" in errors[0]


@pytest.mark.parametrize("rule", ["final_user", "secrets", "syntax_pin"])
def test_dockerfile_exception_commands_require_owner_yes(tmp_path: Path, rule: str, monkeypatch: pytest.MonkeyPatch) -> None:

    (tmp_path / "Dockerfile").write_text("# syntax=docker/dockerfile:1\nFROM scratch\nARG TOKEN\n")
    today = date(2026, 12, 30)
    added = run_exception_cli(
        tmp_path,
        ["add", "override", f"dockerfile.{rule}", "--scope", "Dockerfile", "--reason", "owner accepts", "--expires", "2099-01-01"],
        today,
    )
    assert added.returncode == 0, added.stderr
    identifier = re.search(r"\b[0-9a-f]{12}\b", added.stdout)
    assert identifier is not None
    monkeypatch.chdir(tmp_path)
    if rule == "syntax_pin":
        assert main([str(tmp_path / "Dockerfile")]) == 1
    else:
        assert any(f"dockerfile.{rule}" in e for e in findings(tmp_path, ["Dockerfile"], {}))
    assert run_exception_cli(tmp_path, ["yes", identifier[0], "--said", "Yes, accept this exception"], today).returncode == 0
    if rule == "syntax_pin":
        assert main([str(tmp_path / "Dockerfile")]) == 0
    else:
        assert not any(f"dockerfile.{rule}" in e for e in findings(tmp_path, ["Dockerfile"], {}))


@pytest.mark.parametrize("instruction", ["ARG PGPASSWORD", "ENV AWS_SECRET_ACCESS_KEY=x", "ARG APIKEY", "COPY .env* /app/"])
def test_other_secret_spellings_are_refused(tmp_path: Path, instruction: str) -> None:

    path = tmp_path / "Dockerfile"
    path.write_text("FROM scratch\nUSER 1000\n" + instruction + "\n")
    assert any("dockerfile.secrets" in error for error in check_file(path, "Dockerfile", set()))
