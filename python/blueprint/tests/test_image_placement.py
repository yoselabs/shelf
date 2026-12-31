from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint.image_placement.__main__ import main as context_command

from blueprint import compose_model, image_moves, image_placement

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


def _placement_files(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True, timeout=60)


@pytest.fixture
def placement_repo(repo: Repo) -> Path:
    return repo.root


def test_apply_moves_a2kay_image_with_built_pages_and_bind_mounts(placement_repo: Path) -> None:
    repo = placement_repo
    files = {
        "backend/pyproject.toml": '[project]\nname = "app"\nversion = "0"\n',
        "backend/uv.lock": "version = 1\n",
        "backend/src/app.py": "",
        "frontend/package.json": "{}\n",
        "frontend/dist/index.html": "",
        "deploy/Dockerfile": (
            "FROM scratch AS build\nCOPY backend/pyproject.toml backend/uv.lock /app/\n"
            "RUN --mount=type=bind,source=backend/uv.lock,target=/uv.lock true\n"
            "COPY backend/src /app/src\nCOPY frontend/dist /app/static\n"
        ),
        ".dockerignore": ".git\nbackend/.venv\n",
        "deploy/smoke.sh": "#!/bin/sh\nexit 0\n",
        "deploy/compose.yml": "services:\n  app:\n    image: app:main\n",
        ".github/workflows/publish.yml": "file: deploy/Dockerfile\npaths: ['deploy/Dockerfile']\n",
        "notes.txt": "deploy/Dockerfile\n",
    }
    _placement_files(repo, files)
    (repo / "deploy/smoke.sh").chmod(0o755)
    assert image_placement.owners(repo, "deploy/Dockerfile") == ("backend",)
    output = image_moves.apply(repo)
    assert not (repo / "deploy/Dockerfile").exists()
    assert (repo / "backend/Dockerfile").is_file()
    assert image_placement.context(repo, "backend/Dockerfile") == "."
    assert (repo / "backend/Dockerfile.dockerignore").read_text() == ".git\nbackend/.venv\n"
    assert not (repo / ".dockerignore").exists()
    assert (repo / "backend/smoke.sh").stat().st_mode & 0o111
    assert not (repo / "deploy/smoke.sh").exists()
    assert (repo / ".github/workflows/publish.yml").read_text() == "file: backend/Dockerfile\npaths: ['backend/Dockerfile']\n"
    assert "moved deploy/Dockerfile" in output
    assert (repo / "notes.txt").read_text() == "backend/Dockerfile\n"
    assert image_moves.apply(repo) == ""


@pytest.mark.parametrize("symlinked", [False, True])
def test_apply_moves_let_it_brr_service_and_keeps_shared_deployment(placement_repo: Path, *, symlinked: bool) -> None:
    repo = placement_repo
    if symlinked:
        alias = repo.parent / "alias"
        alias.symlink_to(repo, target_is_directory=True)
        repo = alias
    files = {
        "package.json": "{}\n",
        "pnpm-workspace.yaml": "packages:\n  - backend\n",
        "backend/package.json": "{}\n",
        "backend/server.js": "",
        "deploy/Dockerfile": "FROM scratch AS server\nCOPY backend/* /app/\nFROM server AS scanner\nFROM server AS board\n",
        "deploy/Dockerfile.backup": "FROM scratch\nCOPY deploy/backup.sh /backup.sh\n",
        "deploy/backup.sh": "",
        "deploy/compose.yml": "services:\n  server:\n    build: {context: .., dockerfile: deploy/Dockerfile, target: server}\n",
        "deploy/compose.dev.yml": (
            "services:\n  scanner:\n    build:\n      context: ..\n      dockerfile: deploy/Dockerfile\n      target: scanner\n"
        ),
        "publish.sh": "docker build -f deploy/Dockerfile .\ndocker build -f deploy/Dockerfile.backup .\n# foo/deploy/Dockerfile\n",
        ".dockerignore": ".git\nnode_modules\n",
    }
    _placement_files(repo, files)
    assert image_placement.owners(repo, "deploy/Dockerfile") == ("backend",)
    assert image_placement.owners(repo, "deploy/Dockerfile.backup") == ()
    image_moves.apply(repo)
    assert "dockerfile: backend/Dockerfile" in (repo / "deploy/compose.yml").read_text()
    assert (repo / "backend/Dockerfile").is_file()
    assert (repo / "deploy/Dockerfile.backup").is_file()
    assert (repo / ".dockerignore").read_bytes() == (repo / "backend/Dockerfile.dockerignore").read_bytes()
    for name in ("deploy/compose.yml", "deploy/compose.dev.yml"):
        assert "backend/Dockerfile" in (repo / name).read_text()
    docs = image_placement.documents(repo)
    for name, doc in docs.items():
        for value in compose_model.table(doc.get("services")).values():
            selected = compose_model.build(repo, name, compose_model.table(value))
            assert selected is not None
            assert selected[0] == (repo / "backend/Dockerfile").resolve()
    assert (repo / "publish.sh").read_text() == (
        "docker build -f backend/Dockerfile .\ndocker build -f deploy/Dockerfile.backup .\n# foo/deploy/Dockerfile\n"
    )
    assert image_placement.context(repo, "backend/Dockerfile") == "."
    assert image_moves.apply(repo) == ""


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('COPY ["backend/package.json", "/app/"]\nCOPY --from=build frontend/src /static\n', ("backend",)),
        ("COPY backend/src /app\nCOPY frontend/src /web\n", ("backend", "frontend")),
        ("ADD https://example.org/archive /app\nCOPY deploy/backup.sh /backup\n", ()),
        ("RUN --mount=type=bind,src=backend/package.json,target=/app/package.json true\n", ("backend",)),
    ],
)
def test_ownership_uses_application_sources(placement_repo: Path, text: str, expected: tuple[str, ...]) -> None:
    _placement_files(placement_repo, {"backend/package.json": "{}", "frontend/package.json": "{}", "deploy/Dockerfile": text})
    assert image_placement.owners(placement_repo, "deploy/Dockerfile") == expected


@pytest.mark.parametrize(
    "approval",
    [
        '[image]\ndockerfile = "deploy/Dockerfile"\n',
        '[[override]]\nid = "dockerfile.final_user"\nscope = "deploy/Dockerfile:2"\n',
    ],
)
def test_apply_preserves_owner_approval_paths(placement_repo: Path, approval: str) -> None:
    files = {
        "backend/package.json": "{}",
        "deploy/Dockerfile": "COPY backend/package.json /app/\n",
        ".config/blueprint.toml": approval,
    }
    _placement_files(placement_repo, files)
    output = image_moves.apply(placement_repo)
    assert "blueprint image yes" in output or "blueprint exception" in output
    assert (placement_repo / "deploy/Dockerfile").exists()
    assert (placement_repo / ".config/blueprint.toml").read_text() == approval


def test_two_images_cannot_claim_the_same_target(placement_repo: Path) -> None:
    files = {
        "backend/package.json": "{}",
        "Dockerfile": "COPY backend/package.json /app/\n",
        "deploy/Dockerfile": "COPY backend/package.json /app/\n",
    }
    _placement_files(placement_repo, files)
    assert "target" in image_moves.apply(placement_repo)
    assert (placement_repo / "Dockerfile").is_file()
    assert (placement_repo / "deploy/Dockerfile").is_file()


@pytest.mark.parametrize(("source", "owner"), [("src/app.js", (".",)), ("deploy/backup.sh", ())])
def test_root_service_owns_application_sources_only(placement_repo: Path, source: str, owner: tuple[str, ...]) -> None:
    _placement_files(placement_repo, {"package.json": "{}", "deploy/Dockerfile": f"FROM scratch\nCOPY {source} /app/\n"})
    assert image_placement.owners(placement_repo, "deploy/Dockerfile") == owner


@pytest.mark.parametrize(
    ("dockerfile", "copy", "expected"),
    [
        ("backend/Dockerfile", "package.json", "backend"),
        ("backend/Dockerfile", "backend/package.json", "."),
        ("backend/Dockerfile", "missing.json", "backend"),
        ("backend/Dockerfile", ".", "backend"),
        ("deploy/Dockerfile", "backend/package.json", "."),
    ],
)
def test_context_follows_plain_copy_sources(placement_repo: Path, dockerfile: str, copy: str, expected: str) -> None:
    _placement_files(placement_repo, {"backend/package.json": "{}", dockerfile: f"FROM scratch\nCOPY {copy} /app/\n"})
    assert image_placement.context(placement_repo, dockerfile) == expected


def test_context_prefers_compose_to_image_approval_then_to_source_inference(placement_repo: Path) -> None:
    files = {
        "backend/package.json": "{}",
        "backend/Dockerfile": "FROM scratch\nCOPY backend/package.json /app/\n",
        ".config/blueprint.toml": '[image]\ndockerfile = "backend/Dockerfile"\ncontext = "backend"\n',
    }
    _placement_files(placement_repo, files)
    assert image_placement.context(placement_repo, "backend/Dockerfile") == "backend"
    docs: dict[str, compose_model.Document] = {
        "deploy/compose.yml": {"services": {"app": {"build": {"context": "..", "dockerfile": "backend/Dockerfile"}}}},
    }
    assert image_placement.context(placement_repo, "backend/Dockerfile", docs) == "."


def test_dockerfile_specific_ignore_wins_and_shared_smoke_stays(placement_repo: Path) -> None:
    files = {
        "backend/package.json": "{}",
        "deploy/Dockerfile": "FROM scratch\nCOPY backend/package.json /app/\n",
        "deploy/Dockerfile.backup": "FROM scratch\nCOPY deploy/backup.sh /backup\n",
        "deploy/backup.sh": "",
        "deploy/smoke.sh": "#!/bin/sh\nexit 0\n",
        "deploy/Dockerfile.dockerignore": "backend/cache\n",
        ".dockerignore": "root-only\n",
    }
    _placement_files(placement_repo, files)
    image_moves.apply(placement_repo)
    assert (placement_repo / "backend/Dockerfile.dockerignore").read_text() == "backend/cache\n"
    assert (placement_repo / ".dockerignore").read_text() == "root-only\n"
    assert (placement_repo / "deploy/smoke.sh").is_file()


def test_an_unrewritable_compose_build_leaves_the_entire_move_unwritten(placement_repo: Path) -> None:
    files = {
        "backend/package.json": "{}",
        "Dockerfile": "FROM scratch\nCOPY backend/package.json /app/\n",
        "compose.yml": "services:\n  app:\n    build: .\n",
        ".dockerignore": ".git\n",
        "publish.sh": "docker build -f Dockerfile .\n",
    }
    _placement_files(placement_repo, files)
    before = {p: p.read_bytes() for p in placement_repo.rglob("*") if p.is_file()}
    assert "compose.yml:3: implicit Dockerfile" in image_moves.apply(placement_repo)
    assert {p: p.read_bytes() for p in placement_repo.rglob("*") if p.is_file()} == before


def test_ambiguous_ownership_is_reported_without_moving(placement_repo: Path) -> None:
    files = {
        "backend/package.json": "{}",
        "frontend/package.json": "{}",
        "deploy/Dockerfile": "FROM scratch\nCOPY backend/package.json frontend/package.json /app/\n",
    }
    _placement_files(placement_repo, files)
    assert "no clear owner" in image_moves.apply(placement_repo)
    assert (placement_repo / "deploy/Dockerfile").is_file()


def test_distinctive_image_suffix_is_used_only_when_needed(placement_repo: Path) -> None:
    files = {
        "backend/package.json": "{}",
        "deploy/Dockerfile.server": "FROM scratch\nCOPY backend/package.json /app/\n",
    }
    _placement_files(placement_repo, files)
    image_moves.apply(placement_repo)
    assert (placement_repo / "backend/Dockerfile").is_file()
    _placement_files(placement_repo, {"deploy/Dockerfile.scanner": "FROM scratch\nCOPY backend/package.json /app/\n"})
    image_moves.apply(placement_repo)
    assert (placement_repo / "backend/Dockerfile.scanner").is_file()


@pytest.mark.parametrize(("arguments", "code"), [(["--help"], 0), (["--unknown"], 2)])
def test_context_command_help_and_unknown_flags_write_nothing(tmp_path: Path, arguments: list[str], code: int) -> None:
    with pytest.raises(SystemExit) as error:
        context_command(arguments)
    assert error.value.code == code
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("name", ["tools/x.Dockerfile", "scripts/prune/test.Dockerfile", "docker/Dockerfile"])
def test_apply_leaves_owned_images_outside_root_and_deploy(placement_repo: Path, name: str) -> None:
    files = {"backend/package.json": "{}", name: "FROM scratch\nCOPY backend/package.json /app/\n"}
    _placement_files(placement_repo, files)
    assert image_moves.apply(placement_repo) == ""
    assert (placement_repo / name).is_file()
    assert image_placement.findings(placement_repo) == []


def test_root_image_move_preserves_nested_local_references(placement_repo: Path) -> None:
    repo = placement_repo
    command = "docker build -f Dockerfile .\nsh smoke.sh image\n"
    files = {
        "backend/package.json": "{}",
        "Dockerfile": "FROM scratch\nCOPY backend/package.json /app/\n",
        "smoke.sh": "#!/bin/sh\nexit 0\n",
        "package.json": '{"scripts":{"build":"docker build -f Dockerfile .","test":"sh smoke.sh image"}}',
        "publish.sh": command,
        ".github/workflows/publish.yml": "file: Dockerfile\nrun: sh smoke.sh image\n",
        "worker/justfile": command,
        "worker/package.json": '{"scripts":{"build":"docker build -f Dockerfile .","test":"sh smoke.sh image"}}',
        "worker/smoke.sh": "#!/bin/sh\nexit 0\n",
        "worker/Dockerfile": "FROM scratch\n",
        "compose.yml": "services:\n  app:\n    build: {context: ., dockerfile: Dockerfile}\n",
        "worker/compose.yml": "services:\n  worker:\n    build: {context: ., dockerfile: Dockerfile}\n",
    }
    _placement_files(repo, files)
    output = image_moves.apply(repo)
    assert (repo / "publish.sh").read_text() == command.replace("Dockerfile", "backend/Dockerfile").replace("smoke.sh", "backend/smoke.sh")
    assert (repo / ".github/workflows/publish.yml").read_text() == "file: backend/Dockerfile\nrun: sh backend/smoke.sh image\n"
    assert (repo / "package.json").read_text() == files["package.json"].replace("Dockerfile", "backend/Dockerfile").replace(
        "smoke.sh", "backend/smoke.sh"
    )
    for name in ("worker/justfile", "worker/package.json", "worker/compose.yml", "worker/smoke.sh"):
        assert (repo / name).read_text() == files[name]
    assert "moved Dockerfile" in output
    assert "backend/Dockerfile" in (repo / "compose.yml").read_text()


def test_discovery_only_requests_cached_tracked_files(placement_repo: Path) -> None:
    _placement_files(placement_repo, {"Dockerfile": "FROM scratch\n"})
    tracked = image_placement.tracked_files(placement_repo)
    (placement_repo / "deploy").mkdir()
    (placement_repo / "deploy/Dockerfile").write_text("FROM scratch\n")
    (placement_repo / "compose.yml").write_text("invalid")
    assert image_placement.tracked_files(placement_repo) == tracked
    assert image_placement.dockerfiles(placement_repo) == ["Dockerfile"]
    assert image_placement.documents(placement_repo) == {}


@pytest.mark.parametrize("broken", [b'COPY "unterminated /app\n', b"COPY \xff /app\n"])
def test_audit_reports_bad_dockerfiles_and_continues(placement_repo: Path, broken: bytes) -> None:
    files = {"backend/package.json": "{}", "Dockerfile": "", "deploy/Dockerfile": "COPY backend/package.json /app\n"}
    _placement_files(placement_repo, files)
    (placement_repo / "Dockerfile").write_bytes(broken)
    findings = image_placement.findings(placement_repo)
    assert any("Dockerfile: image placement could not be checked" in evidence for evidence, _ in findings)
    assert any("deploy/Dockerfile belongs with service backend" in evidence for evidence, _ in findings)


def test_audit_reports_conflicting_compose_contexts(placement_repo: Path) -> None:
    files = {
        "backend/package.json": "{}",
        "Dockerfile": "COPY backend/package.json /app\n",
        "compose.yml": "services:\n  app:\n    build: {context: ., dockerfile: Dockerfile}\n",
        "compose.dev.yml": "services:\n  app:\n    build: {context: backend, dockerfile: ../Dockerfile}\n",
    }
    _placement_files(placement_repo, files)
    assert "several build contexts" in image_placement.findings(placement_repo)[0][0]


def test_audit_does_not_parse_compose_for_service_local_images(placement_repo: Path) -> None:
    _placement_files(placement_repo, {"backend/Dockerfile": "FROM scratch\n", "compose.yml": "invalid"})

    assert image_placement.findings(placement_repo) == []


def test_reference_scan_includes_ordinary_files_with_previously_filtered_names(placement_repo: Path) -> None:
    files = {
        "backend/package.json": "{}",
        "deploy/Dockerfile": "COPY backend/package.json /app\n",
        "scripts/refresh-token.sh": "docker build -f deploy/Dockerfile .\n",
        "docs/secret-handling.md": "Build with deploy/Dockerfile\n",
    }
    _placement_files(placement_repo, files)
    output = image_moves.apply(placement_repo)
    assert (placement_repo / "scripts/refresh-token.sh").read_text() == "docker build -f backend/Dockerfile .\n"
    assert "moved deploy/Dockerfile" in output
    assert (placement_repo / "docs/secret-handling.md").read_text() == "Build with backend/Dockerfile\n"


def test_ownership_reads_sources_without_a_stage_guard(placement_repo: Path) -> None:
    _placement_files(placement_repo, {"backend/package.json": "{}", "deploy/Dockerfile": "COPY backend/package.json /app\n"})
    assert image_placement.owners(placement_repo, "deploy/Dockerfile") == ("backend",)


def test_a_move_finds_a_tool_that_resolves_only_inside_the_repository(
    placement_repo: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = shutil.which("conftest")
    shims = tmp_path_factory.mktemp("shims")
    shim = shims / "conftest"
    shim.write_text(
        f'#!/bin/sh\ncase "$PWD/" in "{placement_repo.resolve()}"/*) exec "{real}" "$@";; esac\necho "No version is set" >&2\nexit 1\n'
    )
    shim.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shims}{os.pathsep}{os.environ['PATH']}")
    _placement_files(
        placement_repo,
        {
            "backend/pyproject.toml": '[project]\nname = "app"\nversion = "0"\n',
            "backend/src/app.py": "",
            "deploy/Dockerfile": "FROM scratch\nCOPY backend/src /app\n",
            "deploy/compose.yml": "services:\n  app:\n    build: {context: .., dockerfile: deploy/Dockerfile}\n",
        },
    )
    assert "moved deploy/Dockerfile" in image_moves.apply(placement_repo)
