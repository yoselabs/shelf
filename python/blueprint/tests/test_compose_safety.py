from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint.compose_safety import check
from blueprint.model_types import Override
from blueprint.runner import orphan_override_notices
from stream_proc.testing import popen_from_run

from blueprint import compose_schema

if TYPE_CHECKING:
    from pathlib import Path


def _binary() -> str:
    result = subprocess.run(["mise", "which", "conftest"], capture_output=True, text=True, check=True)
    return result.stdout.strip()


def _check(root: Path) -> subprocess.CompletedProcess[str]:

    return check(root, sorted(p.relative_to(root).as_posix() for p in root.rglob("*compose*.yml")), conftest=_binary())


@pytest.mark.parametrize(
    ("setting", "rule"),
    [
        ("privileged: true", "privileged"),
        ("network_mode: host", "host_network"),
        ("volumes: [/var/run/docker.sock:/var/run/docker.sock]", "docker_socket"),
        ('ports: ["0.0.0.0:80:80"]', "unbound_port"),
        ('ports: ["[::]:80:80"]', "unbound_port"),
        ("restart: unless-stopped", "healthcheck"),
    ],
)
def test_compose_safety_without_deployed_trait(tmp_path: Path, setting: str, rule: str) -> None:
    (tmp_path / "compose.yml").write_text(f"services:\n  app:\n    image: external:1\n    {setting}\n")
    out = _check(tmp_path)
    assert out.returncode == 1, out.stdout + out.stderr
    assert f"compose.{rule}" in out.stdout
    assert "default_network" not in out.stdout


def test_overlay_health_and_own_published_image_health_count(tmp_path: Path) -> None:
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy/Dockerfile").write_text("FROM scratch AS base\nHEALTHCHECK CMD true\nFROM base\n")
    (tmp_path / "deploy/compose.yml").write_text(
        "services:\n  app:\n    image: ghcr.io/org/app:${IMAGE_TAG:?set}\n"
        "  db:\n    image: postgres:17\n    healthcheck: {test: [CMD, true]}\n"
    )
    (tmp_path / "deploy/compose.local.yml").write_text("services:\n  db:\n    ports: ['127.0.0.1:5432:5432']\n")
    out = _check(tmp_path)
    assert out.returncode == 0, out.stdout + out.stderr


def test_build_target_and_one_shot_service(tmp_path: Path) -> None:
    (tmp_path / "Dockerfile").write_text("FROM scratch AS runtime\nHEALTHCHECK CMD true\nFROM scratch AS job\n")
    (tmp_path / "compose.yml").write_text(
        "services:\n  app:\n    build: {context: ., target: runtime}\n  migrate:\n    image: tool:1\n"
        "  db:\n    image: postgres:17\n    healthcheck: {test: [CMD, true]}\n"
        "    depends_on: {migrate: {condition: service_completed_successfully}}\n"
    )
    out = _check(tmp_path)
    assert out.returncode == 0, out.stdout + out.stderr


def test_disabled_health_does_not_pass(tmp_path: Path) -> None:
    (tmp_path / "compose.yml").write_text("services:\n  app:\n    image: external:1\n    healthcheck: {disable: true}\n")
    assert _check(tmp_path).returncode == 1


def test_a_published_stage_does_not_borrow_the_last_stage_healthcheck(tmp_path: Path) -> None:
    (tmp_path / "Dockerfile").write_text("FROM scratch AS scanner\nFROM scratch AS board\nHEALTHCHECK CMD true\n")
    (tmp_path / "compose.yml").write_text("services:\n  scanner:\n    image: ghcr.io/org/scanner:${IMAGE_TAG:?set}\n")
    out = _check(tmp_path)
    assert out.returncode == 1
    assert "scanner" in out.stdout


@pytest.mark.parametrize(("service", "healthcheck", "code"), [("app", "HEALTHCHECK CMD true\n", 0), ("app", "", 1)])
def test_a_deploy_compose_reads_health_from_the_dockerfile_beside_the_service(
    tmp_path: Path, service: str, healthcheck: str, code: int
) -> None:
    for folder in ("backend", "frontend", "deploy"):
        (tmp_path / folder).mkdir()
    (tmp_path / "backend/pyproject.toml").write_text('[project]\nname = "app"\nversion = "0"\n')
    (tmp_path / "frontend/package.json").write_text("{}\n")
    (tmp_path / "backend/Dockerfile").write_text("FROM scratch\n" + healthcheck)
    (tmp_path / "deploy/compose.yml").write_text(f"services:\n  {service}:\n    image: ghcr.io/org/app:${{IMAGE_TAG:?set}}\n")
    out = _check(tmp_path)
    assert out.returncode == code, out.stdout + out.stderr


def test_a_separate_project_dockerfile_does_not_supply_health(tmp_path: Path) -> None:
    (tmp_path / "first").mkdir()
    (tmp_path / "second").mkdir()
    (tmp_path / "first/compose.yml").write_text("services:\n  app:\n    image: ghcr.io/org/app:${IMAGE_TAG:?set}\n")
    (tmp_path / "second/compose.yml").write_text("services:\n  app:\n    build: .\n")
    (tmp_path / "second/Dockerfile").write_text("FROM scratch\nHEALTHCHECK CMD true\n")
    out = _check(tmp_path)
    assert out.returncode == 1
    assert "first/compose.yml" in out.stdout


def test_an_image_override_is_an_addition_and_keeps_main_health(tmp_path: Path) -> None:
    (tmp_path / "compose.yml").write_text("services:\n  app:\n    image: external:1\n    healthcheck: {test: [CMD, true]}\n")
    (tmp_path / "compose.override.yml").write_text("services:\n  app:\n    image: external:2\n")
    out = _check(tmp_path)
    assert out.returncode == 0, out.stdout + out.stderr


def test_fragments_share_health_additions_without_hiding_other_variants(tmp_path: Path) -> None:
    (tmp_path / "compose.yml").write_text("services:\n  app:\n    image: external:1\n")
    (tmp_path / "compose.health.yml").write_text("services:\n  app:\n    healthcheck: {test: [CMD, true]}\n")
    assert _check(tmp_path).returncode == 0
    (tmp_path / "compose.other.yml").write_text("services:\n  app:\n    ports: ['127.0.0.1:80:80']\n")
    assert _check(tmp_path).returncode == 1


def test_long_port_syntax_and_service_override(tmp_path: Path) -> None:
    (tmp_path / "compose.yml").write_text(
        "services:\n  app:\n    image: external:1\n    ports: [{target: 80, published: '80', host_ip: '::'}]\n"
        "    healthcheck: {test: [CMD, true]}\n"
    )
    out = _check(tmp_path)
    assert out.returncode == 1
    assert "compose.unbound_port" in out.stdout
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config/blueprint.toml").write_text(
        '[[override]]\nid = "compose.unbound_port"\nscope = "service:app"\nreason = "owner accepts public HTTP"\n'
        'expires = 2099-01-01\ndecided_by = "owner"\nconfirmed_on = 2026-12-30\n'
    )
    assert _check(tmp_path).returncode == 0


def test_policy_override_is_not_orphaned() -> None:

    assert (
        orphan_override_notices(
            (Override("compose.host_network", "owner accepts", "service:caddy"),), {"stack.compose.architecture"}, set()
        )
        == ()
    )


@pytest.mark.parametrize("ports", ["[80]", "['80']", "[':80:80']", "[{target: 80, published: '80'}]", "['${HOST_IP:-0.0.0.0}:80:80']"])
def test_every_interface_forms_are_refused(tmp_path: Path, ports: str) -> None:
    (tmp_path / "compose.yml").write_text(
        f"services:\n  app:\n    image: external:1\n    ports: {ports}\n    healthcheck: {{test: [CMD, true]}}\n"
    )
    out = _check(tmp_path)
    assert out.returncode == 1, out.stdout + out.stderr
    assert "compose.unbound_port" in out.stdout


def test_schema_checks_main_with_additions_without_loading_environment_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:

    (tmp_path / "compose.yml").write_text("services:\n  app:\n    image: external:1\n")
    (tmp_path / "compose.local.yml").write_text("services:\n  app:\n    ports: ['127.0.0.1:80:80']\n")
    run = subprocess.run
    calls: list[list[str]] = []

    def fake(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if argv[0] == "docker":
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, "", "")
        return run(argv, cwd=tmp_path, capture_output=True, text=True, check=True, timeout=30)

    binary = _binary()
    monkeypatch.setattr(subprocess, "run", fake)
    monkeypatch.setattr(subprocess, "Popen", popen_from_run(fake))
    assert compose_schema.check(tmp_path, ["compose.yml", "compose.local.yml"], command=["docker", "compose"], conftest=binary) == 0
    assert len(calls) == 1
    assert calls[0][-4:] == ["config", "--no-interpolate", "--no-env-resolution", "-q"]
    assert calls[0][calls[0].index("-f") + 1] == "compose.yml"
    assert "compose.local.yml" in calls[0]
    assert "--env-file" in calls[0]
