from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from blueprint import image_moves, image_placement, receipt

if TYPE_CHECKING:
    from blueprint.testing import Repo


def _reference_repo_files(repo: Repo, extra: dict[str, str]) -> None:
    files = {
        "backend/pyproject.toml": '[project]\nname = "app"\nversion = "0"\n',
        "backend/src/app.py": "",
        "deploy/Dockerfile": "FROM scratch\nCOPY backend/src /app\n",
        "deploy/smoke.sh": "#!/bin/sh\nexit 0\n",
        ".dockerignore": ".git\n",
        **extra,
    }
    for name, text in files.items():
        repo.write(name, text)
    repo.git("add", "-A")


def test_a2kay_rewrites_relative_reads_workflow_filters_docs_and_receipt(repo: Repo) -> None:
    _reference_repo_files(
        repo,
        {
            "backend/pyproject.toml": (
                '[project]\nname = "app"\nversion = "0"\n'
                '[tool.example]\nreads = ["../deploy/Dockerfile", "../deploy/smoke.sh", "../.dockerignore"]\n'
            ),
            ".github/workflows/image.yml": ("file: deploy/Dockerfile\npaths: ['.dockerignore', 'deploy/smoke.sh']\n# .dockerignore\n"),
            "AGENTS.md": "Build deploy/Dockerfile; run deploy/smoke.sh.\n",
            "docs/images.md": "Use deploy/Dockerfile. A smoke.sh and .dockerignore belong beside an image.\n",
            "other/justfile": "cat .dockerignore\nsh smoke.sh\n",
        },
    )
    entry = receipt.Entry("deploy/Dockerfile", receipt.digest(repo.root, "deploy/Dockerfile") or "", "images.safety", "1")
    repo.write(receipt.FILE, receipt.text([entry]))
    repo.git("add", "-A")
    output = image_moves.apply(repo.root)
    assert "moved deploy/Dockerfile" in output
    assert (repo.root / "backend/pyproject.toml").read_text().endswith('reads = ["Dockerfile", "smoke.sh", "Dockerfile.dockerignore"]\n')
    assert (repo.root / ".github/workflows/image.yml").read_text() == (
        "file: backend/Dockerfile\npaths: ['backend/Dockerfile.dockerignore', 'backend/smoke.sh']\n# backend/Dockerfile.dockerignore\n"
    )
    assert (repo.root / "AGENTS.md").read_text() == "Build backend/Dockerfile; run backend/smoke.sh.\n"
    assert (repo.root / "docs/images.md").read_text() == ("Use backend/Dockerfile. A smoke.sh and .dockerignore belong beside an image.\n")
    assert (repo.root / "other/justfile").read_text() == "cat .dockerignore\nsh smoke.sh\n"
    entries = receipt.load(repo.root)
    assert "deploy/Dockerfile" not in entries
    assert entries["backend/Dockerfile"] == receipt.Entry("backend/Dockerfile", entry.sha256, entry.row, entry.version)
    assert receipt.classify(repo.root, {}) == {"backend/Dockerfile": "current"}
    assert image_moves.apply(repo.root) == ""


@pytest.mark.parametrize(
    "reference",
    [
        'path = "deploy" / "Dockerfile"\n',
        'path = join("deploy", "Dockerfile")\n',
        'path = Path("deploy") / "Dockerfile"\n',
        "cd deploy\ndocker build .\n",
        "working-directory: deploy\nrun: docker build .\n",
        "docker build --tag app deploy/\n",
        "files = deploy/Dockerfile*\n",
        "files = deploy/*Dockerfile\n",
    ],
)
def test_indirect_reference_refuses_every_write_with_file_and_line(repo: Repo, reference: str) -> None:
    _reference_repo_files(repo, {"scripts/publish.txt": "start\n" + reference, "notes.md": "deploy/Dockerfile\n"})
    before = {name: (repo.root / name).read_bytes() for name in repo.git("ls-files").splitlines()}
    output = image_moves.apply(repo.root)
    assert "scripts/publish.txt:2: cannot rewrite" in output
    assert "kept all image files" in output
    assert not (repo.root / "backend/Dockerfile").exists()
    assert not (repo.root / "backend/smoke.sh").exists()
    assert not (repo.root / "backend/Dockerfile.dockerignore").exists()
    assert {name: (repo.root / name).read_bytes() for name in before} == before


def test_unrelated_deploy_mentions_do_not_refuse_a_move(repo: Repo) -> None:
    _reference_repo_files(
        repo,
        {
            "notes.md": 'Use deploy/compose.yml; path = "deploy" / "compose.yml"; join("deploy", "compose.yml").\n',
            "backup.sh": "ls deploy/Dockerfile.backup*\ndocker build . # deploy\n",
        },
    )
    assert "moved deploy/Dockerfile" in image_moves.apply(repo.root)
    assert (repo.root / "notes.md").read_text().startswith("Use deploy/compose.yml")


@pytest.mark.parametrize("name", ["CHANGELOG.md", "changes/image.md", ".config/blueprint/images.just"])
def test_generated_and_history_files_neither_block_the_move_nor_change(repo: Repo, name: str) -> None:
    text = 'case "$f" in deploy/*) ctx=. ;; esac  # deploy/Dockerfile\n'
    _reference_repo_files(repo, {name: text})
    assert "moved deploy/Dockerfile" in image_moves.apply(repo.root)
    assert (repo.root / name).read_text() == text


@pytest.mark.parametrize("name", [".config/rule-floor.json", ".config/escapes.json"])
def test_a_saved_record_naming_the_old_path_refuses_the_move(repo: Repo, name: str) -> None:
    _reference_repo_files(repo, {name: "deploy/Dockerfile\n"})
    output = image_moves.apply(repo.root)
    assert f"{name}:1:" in output
    assert (repo.root / "deploy/Dockerfile").is_file()
    assert (repo.root / name).read_text() == "deploy/Dockerfile\n"
    assert not (repo.root / "backend/Dockerfile").exists()


def test_the_managed_agents_block_is_left_to_render(repo: Repo) -> None:
    block = "<!-- blueprint:begin -->\ndeploy/Dockerfile\n<!-- blueprint:end -->\n"
    _reference_repo_files(repo, {"AGENTS.md": "Build deploy/Dockerfile\n" + block})
    assert "moved deploy/Dockerfile" in image_moves.apply(repo.root)
    assert (repo.root / "AGENTS.md").read_text() == "Build backend/Dockerfile\n" + block


def test_specific_ignore_and_smoke_references_move_together(repo: Repo) -> None:
    _reference_repo_files(
        repo,
        {
            "deploy/Dockerfile.dockerignore": ".git\n",
            "manifest.toml": 'paths = ["deploy/Dockerfile.dockerignore", "deploy/smoke.sh"]\n',
        },
    )
    assert "moved deploy/Dockerfile" in image_moves.apply(repo.root)
    assert (repo.root / "manifest.toml").read_text() == ('paths = ["backend/Dockerfile.dockerignore", "backend/smoke.sh"]\n')
    assert (repo.root / ".dockerignore").exists()


def test_non_utf8_reference_file_preserves_bytes_while_rewriting(repo: Repo) -> None:
    _reference_repo_files(repo, {"notes.txt": ""})
    (repo.root / "notes.txt").write_bytes(b"\xff deploy/Dockerfile\n")
    assert "moved deploy/Dockerfile" in image_moves.apply(repo.root)
    assert (repo.root / "notes.txt").read_bytes() == b"\xff backend/Dockerfile\n"


def test_shared_ignore_references_stay_at_the_root(repo: Repo) -> None:
    _reference_repo_files(
        repo,
        {
            "deploy/Dockerfile.backup": "FROM scratch\nCOPY deploy/backup.sh /backup\n",
            "deploy/backup.sh": "",
            ".dockerignore": ".git\n# deploy/Dockerfile\n",
            ".github/workflows/image.yml": "paths: ['.dockerignore', 'deploy/Dockerfile']\n",
        },
    )
    assert "moved deploy/Dockerfile" in image_moves.apply(repo.root)
    assert (repo.root / ".github/workflows/image.yml").read_text() == "paths: ['.dockerignore', 'backend/Dockerfile']\n"
    assert (repo.root / ".dockerignore").exists()
    assert (repo.root / "backend/Dockerfile.dockerignore").exists()
    assert (repo.root / ".dockerignore").read_bytes() == b".git\n# backend/Dockerfile\n"
    assert (repo.root / "backend/Dockerfile.dockerignore").read_bytes() == b".git\n# backend/Dockerfile\n"


def test_rewritten_receipted_image_stays_current(repo: Repo) -> None:
    _reference_repo_files(repo, {"deploy/Dockerfile": "FROM scratch\nCOPY backend/src /app\n# deploy/Dockerfile\n"})
    digest = receipt.digest(repo.root, "deploy/Dockerfile")
    assert digest is not None
    repo.write(receipt.FILE, receipt.text([receipt.Entry("deploy/Dockerfile", digest, "images.safety", "1")]))
    repo.git("add", "-A")
    assert "moved deploy/Dockerfile" in image_moves.apply(repo.root)
    assert receipt.classify(repo.root, {}) == {"backend/Dockerfile": "current"}


@pytest.mark.parametrize("image", ["Dockerfile", "Dockerfile.server"])
def test_image_moves_preserve_hook_file_selectors(repo: Repo, image: str) -> None:
    config = (
        "repos:\n- repo: local\n  hooks:\n  - id: hadolint\n"
        "    entry: hadolint\n    files: (^|/)(Dockerfile|Containerfile)|\\.Dockerfile$\n"
        "    exclude: \\.dockerignore$\n"
    )
    repo.write("backend/package.json", "{}")
    repo.write(image, "FROM scratch\nCOPY backend/package.json /app/\n")
    repo.write(".config/pre-commit-config.yaml", config)
    repo.git("add", "-A")
    assert f"moved {image}" in image_moves.apply(repo.root)
    assert (repo.root / ".config/pre-commit-config.yaml").read_text() == config


def test_suffixed_images_move_with_their_ignores_and_remain_discoverable(repo: Repo) -> None:
    repo.write("backend/package.json", "{}")
    for suffix in ("server", "worker"):
        repo.write(f"deploy/Dockerfile.{suffix}", "FROM scratch\nCOPY backend/package.json /app/\n")
        repo.write(f"deploy/Dockerfile.{suffix}.dockerignore", ".git\n")
    repo.git("add", "-A")
    assert image_placement.dockerfiles(repo.root) == ["deploy/Dockerfile.server", "deploy/Dockerfile.worker"]
    output = image_moves.apply(repo.root)
    for suffix in ("server", "worker"):
        assert f"moved deploy/Dockerfile.{suffix} to backend/Dockerfile.{suffix}" in output
        assert (repo.root / f"backend/Dockerfile.{suffix}.dockerignore").read_text() == ".git\n"
    repo.git("add", "-A")
    assert image_placement.dockerfiles(repo.root) == ["backend/Dockerfile.server", "backend/Dockerfile.worker"]
    assert image_moves.apply(repo.root) == ""
