from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from blueprint.compose_model import build
from blueprint.compose_pins import check_text
from blueprint.dockerfile_safety import findings
from blueprint.model_walk import dockerfiles
from blueprint.testing import run_exception_cli

from blueprint import exception_records, image_apply

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


def test_apply_pins_frontend_without_changing_other_lines(tmp_path: Path) -> None:
    path = tmp_path / "Dockerfile"
    path.write_text("# syntax=docker/dockerfile:1\nFROM scratch\nUSER 1000\n")
    output = image_apply.repair(tmp_path, ["Dockerfile"], lambda image: "sha256:" + "a" * 64)
    assert "@sha256:" + "a" * 64 in path.read_text()
    assert path.read_text().endswith("FROM scratch\nUSER 1000\n")
    assert "pinned" in output


def test_unreachable_registry_leaves_file_unchanged(tmp_path: Path) -> None:
    path = tmp_path / "Dockerfile"
    before = "# syntax=docker/dockerfile:1\nFROM scratch\n"
    path.write_text(before)

    def offline(image: str) -> str:
        message = "offline"
        raise OSError(message)

    assert "registry unreachable" in image_apply.repair(tmp_path, ["Dockerfile"], offline)
    assert path.read_text() == before


def test_apply_requests_expiring_owner_yes_without_excusing_pending(tmp_path: Path) -> None:
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    output = image_apply.propose(tmp_path, [("dockerfile.final_user", "Dockerfile", "Set USER 1000:1000")], date(2026, 12, 30))
    assert "yes or no" in output
    assert "2027-06-28" in output
    assert "administrator" in output
    assert "exception yes" in output
    assert findings(tmp_path, ["Dockerfile"], {})
    assert (
        image_apply.propose(tmp_path, [("dockerfile.final_user", "Dockerfile", "Set USER 1000:1000")], date(2026, 12, 30)).count("waiting")
        == 0
    )


def test_contexts_resolve_relative_to_compose_main(tmp_path: Path) -> None:
    for folder in ("deploy", "backend"):
        selected = build(tmp_path, f"{folder}/compose.yml", {"build": {"context": "..", "dockerfile": f"{folder}/Dockerfile"}})
        assert selected == ((tmp_path / folder / "Dockerfile").resolve(), "")


def test_own_published_images_do_not_need_manual_exemptions() -> None:

    assert check_text("services:\n  app:\n    image: ghcr.io/org/app:${IMAGE_TAG:?required}\n", "deploy/compose.yml") == []
    assert check_text("image: private/image:${VERSION}\n", "compose.yml")
    assert check_text("image: special:tag\n", "compose.yml", ("special:",)) == []


def test_yes_records_owner_words_and_no_leaves_code_to_fix(tmp_path: Path) -> None:
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    today = date(2026, 12, 30)
    image_apply.propose(tmp_path, [("dockerfile.final_user", "Dockerfile", "Set USER 1000")], today)
    record = exception_records.records(exception_records.documents(tmp_path))[0]
    assert findings(tmp_path, ["Dockerfile"], {})
    yes = run_exception_cli(tmp_path, ["yes", record.id, "--said", "Yes, allow administrator until that date"], today)
    assert yes.returncode == 0, yes.stderr
    assert not findings(tmp_path, ["Dockerfile"], {})
    no = run_exception_cli(tmp_path, ["no", record.id], today)
    assert no.returncode == 0, no.stderr
    assert findings(tmp_path, ["Dockerfile"], {})


def test_dockerfile_discovery_in_deploy_and_project_folder(tmp_path: Path) -> None:
    expected = []
    for folder in ("deploy", "backend"):
        path = tmp_path / folder / "Dockerfile"
        path.parent.mkdir()
        path.write_text("FROM scratch\nUSER 1000\n")
        expected.append(path)
    assert dockerfiles(tmp_path) == sorted(expected)


def test_image_apply_moves_an_already_adopted_repos_service_and_is_idempotent(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", '[profile]\nkind = "app"\n')
    repo.write("backend/package.json", "{}\n")
    repo.write("deploy/Dockerfile", "FROM scratch\nCOPY backend/package.json /app/\nUSER 1000\n")
    repo.commit()
    today = date(2026, 12, 30)
    output = image_apply.run(repo.root, today)
    assert "moved deploy/Dockerfile to backend/Dockerfile" in output
    assert not (repo.root / "deploy/Dockerfile").exists()
    assert (repo.root / "backend/Dockerfile").is_file()
    assert image_apply.run(repo.root, today) == ""
