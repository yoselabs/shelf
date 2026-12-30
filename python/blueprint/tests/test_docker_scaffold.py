from __future__ import annotations

import json
import shutil
import subprocess
from collections import UserList
from typing import TYPE_CHECKING

import pytest
from blueprint.dockerfile_safety import check_file as safety
from blueprint.recipes.check_dockerfile_pins import check_file as pins
from blueprint.testing import run_cli, run_container_cli

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _service(root: Path, stack: str, pnpm: str = "10.12.1") -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / ".config").mkdir(exist_ok=True)
    (root / ".config/mise.toml").write_text('[tools]\nuv = "0.13.0"\nnode = "24.4.1"\n')
    if stack == "python":
        (root / ".python-version").write_text("3.13\n")
        (root / "pyproject.toml").write_text('[project]\nname = "service"\nversion = "0.1.0"\n')
        (root / "uv.lock").write_text("version = 1\n")
    else:
        (root / "package.json").write_text(json.dumps({"name": "service", "packageManager": f"pnpm@{pnpm}"}))
        (root / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")


class Registry(UserList[str]):
    def __call__(self, image: str) -> str:
        self.append(image)
        return "sha256:" + "a" * 64


@pytest.fixture
def registry() -> Registry:
    return Registry()


def _init(root: Path, *extra: str, resolver: Callable[[str], str]) -> subprocess.CompletedProcess[str]:
    return run_container_cli(
        [
            "docker",
            "init",
            "--repo",
            str(root),
            "--command",
            "python -m service",
            "--health-url",
            "http://127.0.0.1:8000/health",
            *extra,
        ],
        resolver,
    )


@pytest.mark.parametrize("stack", ["python", "node"])
def test_new_service_gets_pinned_safe_starter_files(tmp_path: Path, registry: Registry, stack: str) -> None:
    _service(tmp_path, stack)
    start = "python -m service" if stack == "python" else "node server.js"
    result = _init(tmp_path, "--command", start, resolver=registry)
    assert result.returncode == 0, result.stderr
    path = tmp_path / "Dockerfile"
    text = path.read_text()
    assert pins(path, "Dockerfile", set()) == []
    assert safety(path, "Dockerfile", set()) == []
    assert "--mount=type=cache" in text
    assert "USER 10001:10001" in text
    assert "HEALTHCHECK" in text
    assert text.count("FROM ") >= 2
    assert f"CMD {json.dumps(start.split())}" in text
    assert text.index("uv.lock" if stack == "python" else "pnpm-lock.yaml") < text.index("COPY . ")
    assert (tmp_path / "Dockerfile.dockerignore").is_file()
    ignore = (tmp_path / "Dockerfile.dockerignore").read_text()
    for excluded in (".git", ".env", ".venv", "node_modules", ".ssh"):
        assert excluded in ignore
    smoke = tmp_path / "deploy/smoke.sh"
    assert smoke.stat().st_mode & 0o111
    assert "docker run" in smoke.read_text()
    assert "healthy" in smoke.read_text()
    assert "docker/dockerfile:1" in registry
    if stack == "python":
        assert "python:3.13-slim-bookworm" in registry
        assert "ghcr.io/astral-sh/uv:0.13.0" in registry
        assert "--no-editable" in text
    else:
        assert "node:24.4.1-bookworm-slim" in registry
        assert "corepack" in text
        assert "pnpm@10.12.1" in text
        assert not any("ghcr.io/pnpm" in image for image in registry)


@pytest.mark.parametrize("pnpm", ["11.0.0", "12.1.0"])
def test_newer_pnpm_uses_its_pinned_tool_image(tmp_path: Path, registry: Registry, pnpm: str) -> None:
    _service(tmp_path, "node", pnpm)
    assert _init(tmp_path, resolver=registry).returncode == 0
    text = (tmp_path / "Dockerfile").read_text()
    assert f"ghcr.io/pnpm/pnpm:{pnpm}" in registry
    assert "COPY --from=ghcr.io/pnpm/pnpm:" in text
    assert "corepack" not in text


@pytest.mark.parametrize("spanning", [False, True])
def test_layout_follows_the_build_context(tmp_path: Path, registry: Registry, *, spanning: bool) -> None:
    _service(tmp_path / "backend", "python")
    args = ["--project", "backend", *(["--context", "."] if spanning else [])]
    result = _init(tmp_path, *args, resolver=registry)
    assert result.returncode == 0, result.stderr
    path = tmp_path / ("deploy/Dockerfile" if spanning else "backend/Dockerfile")
    assert path.is_file()
    assert path.with_name("Dockerfile.dockerignore").is_file()
    assert (tmp_path / "deploy/smoke.sh").is_file()
    assert ("backend/pyproject.toml" if spanning else "COPY pyproject.toml") in path.read_text()


@pytest.mark.parametrize("existing", ["Dockerfile", "Dockerfile.dockerignore", "deploy/smoke.sh"])
def test_each_existing_file_is_preserved(tmp_path: Path, registry: Registry, existing: str) -> None:
    _service(tmp_path, "python")
    path = tmp_path / existing
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("owner content\n")
    path.chmod(0o640)
    assert _init(tmp_path, resolver=registry).returncode == 0
    assert path.read_text() == "owner content\n"
    assert path.stat().st_mode & 0o777 == 0o640
    registry.clear()
    assert _init(tmp_path, resolver=registry).returncode == 0
    assert registry == []


def test_registry_failure_writes_nothing(tmp_path: Path) -> None:
    _service(tmp_path, "python")

    def offline(image: str) -> str:
        raise OSError(image)

    assert _init(tmp_path, resolver=offline).returncode == 2
    assert not (tmp_path / "Dockerfile").exists()
    assert not (tmp_path / "Dockerfile.dockerignore").exists()
    assert not (tmp_path / "deploy/smoke.sh").exists()


@pytest.mark.parametrize("missing", [".python-version", "uv.lock", ".config/mise.toml"])
def test_missing_pins_or_lock_refuse_generation(tmp_path: Path, registry: Registry, missing: str) -> None:
    _service(tmp_path, "python")
    (tmp_path / missing).unlink()
    assert _init(tmp_path, resolver=registry).returncode == 2
    assert not (tmp_path / "Dockerfile").exists()
    assert registry == []


@pytest.mark.parametrize("words", [["docker", "--help"], ["docker", "init", "--help"]])
def test_scaffold_help_writes_nothing(tmp_path: Path, words: list[str]) -> None:
    assert run_cli(words, cwd=tmp_path).returncode == 0
    assert list(tmp_path.iterdir()) == []


def test_scaffold_refuses_unknown_flags(tmp_path: Path) -> None:
    assert run_cli(["docker", "init", "--unknown"], cwd=tmp_path).returncode == 2
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("stack", ["python", "node"])
@pytest.mark.parametrize("tool", ["hadolint", "dockerfmt", "shellcheck"])
def test_generated_files_pass_the_image_and_shell_linters(tmp_path: Path, registry: Registry, stack: str, tool: str) -> None:
    _service(tmp_path, stack)
    pins = tmp_path / ".config/mise.toml"
    pins.write_text(pins.read_text() + 'hadolint = "2.15.1"\n"aqua:reteps/dockerfmt" = "0.5.4"\n')
    executable = shutil.which(tool)
    if tool in {"hadolint", "dockerfmt"} and (mise := shutil.which("mise")):
        resolved = subprocess.run([mise, "which", tool], cwd=tmp_path, capture_output=True, text=True, check=False, timeout=30)
        assert resolved.returncode == 0, resolved.stderr
        executable = resolved.stdout.strip()
    assert executable is not None, f"{tool} is not installed: run just tools"
    assert _init(tmp_path, resolver=registry).returncode == 0
    arguments = {
        "hadolint": [str(tmp_path / "Dockerfile")],
        "dockerfmt": ["--check", "-n", str(tmp_path / "Dockerfile")],
        "shellcheck": [str(tmp_path / "deploy/smoke.sh")],
    }
    result = subprocess.run([executable, *arguments[tool]], capture_output=True, text=True, check=False, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("missing", ["packageManager", "node", "lock"])
def test_missing_node_pins_or_lock_refuse_generation(tmp_path: Path, registry: Registry, missing: str) -> None:
    _service(tmp_path, "node")
    if missing == "packageManager":
        (tmp_path / "package.json").write_text('{"name":"service"}')
    elif missing == "node":
        (tmp_path / ".config/mise.toml").write_text("[tools]\n")
    else:
        (tmp_path / "pnpm-lock.yaml").unlink()
    assert _init(tmp_path, resolver=registry).returncode == 2
    assert registry == []
    assert not (tmp_path / "Dockerfile").exists()


def test_project_reads_repository_pins(tmp_path: Path, registry: Registry) -> None:
    _service(tmp_path / "backend", "python")
    (tmp_path / "backend/.python-version").rename(tmp_path / ".python-version")
    (tmp_path / "backend/.config").rename(tmp_path / ".config")
    assert _init(tmp_path, "--project", "backend", resolver=registry).returncode == 0
    assert "python:3.13-slim-bookworm" in registry
    assert "ghcr.io/astral-sh/uv:0.13.0" in registry


def test_invalid_registry_digest_writes_nothing(tmp_path: Path) -> None:
    _service(tmp_path, "python")

    def invalid_digest(_: str) -> str:
        return "sha256:invalid"

    assert _init(tmp_path, resolver=invalid_digest).returncode == 2
    assert not (tmp_path / "Dockerfile").exists()
    assert not (tmp_path / "deploy/smoke.sh").exists()


@pytest.mark.parametrize(("arguments", "code"), [(["--help"], 0), ([], 2), (["--unknown"], 2), (["one", "two"], 2)])
def test_smoke_help_and_invalid_arguments_do_not_start_a_container(
    tmp_path: Path, registry: Registry, arguments: list[str], code: int
) -> None:
    _service(tmp_path, "python")
    assert _init(tmp_path, resolver=registry).returncode == 0
    result = subprocess.run(
        ["/bin/sh", str(tmp_path / "deploy/smoke.sh"), *arguments],
        env={"PATH": ""},
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == code, result.stderr
    assert "Usage:" in result.stdout + result.stderr


@pytest.mark.parametrize(
    ("state", "code"),
    [("running healthy", 0), ("running unhealthy", 1), ("exited unhealthy", 1), ("running missing", 1), ("running starting", 1)],
)
def test_smoke_observes_health_and_cleans_up_without_a_daemon(tmp_path: Path, registry: Registry, state: str, code: int) -> None:
    _service(tmp_path, "python")
    assert _init(tmp_path, resolver=registry).returncode == 0
    binaries = tmp_path / "bin"
    binaries.mkdir()
    docker = binaries / "docker"
    docker.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >>"$SMOKE_CALLS"\n'
        'case "$1" in\n'
        "run) echo container-id ;;\n"
        'inspect) echo "$SMOKE_STATE" ;;\n'
        "logs|rm) exit 0 ;;\n"
        "*) exit 2 ;;\nesac\n"
    )
    docker.chmod(0o755)
    delay = binaries / "sleep"
    delay.write_text("#!/bin/sh\nexit 0\n")
    delay.chmod(0o755)
    calls = tmp_path / "calls"
    result = subprocess.run(
        ["/bin/sh", str(tmp_path / "deploy/smoke.sh"), "service:sha-example"],
        env={"PATH": str(binaries), "SMOKE_STATE": state, "SMOKE_CALLS": str(calls)},
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == code, result.stderr
    assert "run --detach --pull=never service:sha-example" in calls.read_text()
    assert "rm --force container-id" in calls.read_text()
