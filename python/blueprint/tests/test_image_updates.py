from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.__main__ import main
from blueprint.concerns.stacks.image_updates import RESOLVER, DigestSource, audit_current
from blueprint.model import REGISTRY, Context, Profile, Verdict
from blueprint.runner import judge_row
from blueprint.testing import run_image_update_cli

from blueprint import image_updates

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

OLD = "sha256:" + "a" * 64
NEW = "sha256:" + "b" * 64


def _tracked_dockerfile(_: Path) -> list[str]:
    return ["Dockerfile"]


def _new_digest(_: str) -> str:
    return NEW


def test_audit_lists_same_tag_updates_and_update_changes_only_owner_selected_pin(tmp_path: Path) -> None:
    before = f"# syntax=docker/dockerfile:1@{OLD}\nFROM python:3.13-slim@{OLD} AS build\nFROM build\n"
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(before)
    compose = tmp_path / "compose.yml"
    original = f'services:\n  db:\n    image: "postgres:17@{OLD}" # keep this\n'
    compose.write_text(original)
    calls = []

    def registry(image: str) -> str:
        calls.append(image)
        return NEW

    report = image_updates.audit(tmp_path, ["Dockerfile", "compose.yml"], registry)
    assert len(report.updates) == 3
    assert set(calls) == {"docker/dockerfile:1", "python:3.13-slim", "postgres:17"}
    assert "same tag" in report.text
    assert "version tags are not checked or applied" in report.text
    assert dockerfile.read_text() == before
    assert compose.read_text() == original
    approved = next(u for u in report.updates if u.pin.path == "compose.yml")
    result = image_updates.apply(tmp_path, report, [approved.id], "Yes, update postgres")
    assert "updated" in result
    assert compose.read_text() == original.replace(OLD, NEW)
    assert dockerfile.read_text() == before


def test_arg_image_declaration_is_updated_without_replacing_from_expression(tmp_path: Path) -> None:
    path = tmp_path / "Dockerfile"
    original = f'ARG BASE="python:3.13-slim@{OLD}"\nFROM ${{BASE}}\nUSER 1000\n'
    path.write_text(original)
    report = image_updates.audit(tmp_path, ["Dockerfile"], lambda _: NEW)
    assert len(report.updates) == 1
    image_updates.apply(tmp_path, report, [report.updates[0].id], "Yes")
    assert path.read_text() == original.replace(OLD, NEW)


def test_shared_or_composed_args_are_reported_without_an_unsafe_update(tmp_path: Path) -> None:
    path = tmp_path / "Dockerfile"
    path.write_text(f"ARG BASE=python:3.13@{OLD}\nFROM $BASE AS first\nFROM $BASE\n")
    report = image_updates.audit(tmp_path, ["Dockerfile"], lambda _: NEW)
    assert not report.updates
    assert "shared" in report.text
    path.write_text(f"ARG VERSION=3.13\nARG DIGEST={OLD}\nFROM python:${{VERSION}}@${{DIGEST}}\n")
    report = image_updates.audit(tmp_path, ["Dockerfile"], lambda _: NEW)
    assert not report.updates
    assert "declaration" in report.text


def test_unavailable_registry_is_information_and_own_images_are_never_queried(tmp_path: Path) -> None:
    path = tmp_path / "compose.yml"
    path.write_text(f"image: private.example/db:17@{OLD}\nimage: ghcr.io/org/app:${{IMAGE_TAG:?required}}\n")
    calls = []

    def registry(image: str) -> str:
        calls.append(image)
        message = "private registry"
        raise OSError(message)

    report = image_updates.audit(tmp_path, ["compose.yml"], registry)
    assert calls == ["private.example/db:17"]
    assert not report.updates
    assert "unreachable or private" in report.text


@pytest.mark.parametrize("change", ["file", "registry", "approval"])
def test_stale_or_unknown_approval_refuses_all_writes(tmp_path: Path, change: str) -> None:
    path = tmp_path / "Dockerfile"
    original = f"FROM python:3.13@{OLD}\n"
    path.write_text(original)
    report = image_updates.audit(tmp_path, ["Dockerfile"], lambda _: NEW)
    approval = report.updates[0].id
    if change == "file":
        path.write_text(original + "USER 1000\n")
    elif change == "registry":
        report = image_updates.audit(tmp_path, ["Dockerfile"], lambda _: "sha256:" + "c" * 64)
    else:
        approval = "unknown"
    before = path.read_text()
    with pytest.raises(ValueError, match=r"file changed|approval is stale or unknown"):
        image_updates.apply(tmp_path, report, [approval], "Yes")
    assert path.read_text() == before


def test_update_requires_owner_words_and_rejects_symlinks(tmp_path: Path) -> None:
    path = tmp_path / "Dockerfile"
    path.write_text(f"FROM python:3.13@{OLD}\n")
    report = image_updates.audit(tmp_path, ["Dockerfile"], lambda _: NEW)
    with pytest.raises(ValueError, match="the owner's yes"):
        image_updates.apply(tmp_path, report, [report.updates[0].id], " ")
    (tmp_path / "linked.Dockerfile").symlink_to(path)
    report = image_updates.audit(tmp_path, ["linked.Dockerfile"], lambda _: NEW)
    assert "symlink" in report.text
    assert not report.updates


def test_image_update_cli_help_and_explicit_approval(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["image-update", "--help"])
    assert stop.value.code == 0
    capsys.readouterr()
    path = tmp_path / "Dockerfile"
    original = f"FROM python:3.13@{OLD}\n"
    path.write_text(original)
    with pytest.raises(SystemExit):
        main(["image-update", "--repo", str(tmp_path)])
    assert path.read_text() == original
    report = image_updates.audit(tmp_path, ["Dockerfile"], _new_digest)
    assert (
        run_image_update_cli(
            ["image-update", "--repo", str(tmp_path), "--approve", report.updates[0].id, "--said", "Yes"], _new_digest, _tracked_dockerfile
        )
        == 0
    )
    assert path.read_text() == original.replace(OLD, NEW)


def test_registry_row_is_audit_only_and_unavailable_is_never_failing(tmp_path: Path) -> None:
    (tmp_path / "Dockerfile").write_text(f"FROM private.example/app:1@{OLD}\n")

    def offline(_: str) -> str:
        message = "unavailable"
        raise OSError(message)

    row = next(c for c in REGISTRY if c.id == "stack.images-current")
    assert row.audit_only
    context = Context(repo=tmp_path, profile=Profile("application", (), (), ("dockerfile",), None), env={})
    result = audit_current(context, offline, _tracked_dockerfile)
    assert result.verdict is Verdict.PASSING
    assert "unreachable or private" in result.evidence
    assert any("unreachable or private" in notice for notice in context.notices)


def test_update_command_refuses_unverifiable_approval_when_registry_is_offline(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "Dockerfile"
    before = f"FROM python:3.13@{OLD}\n"
    path.write_text(before)
    approval = image_updates.audit(tmp_path, ["Dockerfile"], lambda _: NEW).updates[0].id

    def offline(_: str) -> str:
        message = "offline"
        raise OSError(message)

    assert (
        run_image_update_cli(
            ["image-update", "--repo", str(tmp_path), "--approve", approval, "--said", "Yes"], offline, _tracked_dockerfile
        )
        == 1
    )
    assert "unreachable or private" in capsys.readouterr().out
    assert path.read_text() == before


def test_selected_reference_keeps_other_identical_references_and_crlf_bytes(tmp_path: Path) -> None:
    path = tmp_path / "Dockerfile"
    before = f"FROM python:3.13@{OLD} AS build\r\nFROM python:3.13@{OLD}\r\n"
    path.write_bytes(before.encode())
    report = image_updates.audit(tmp_path, ["Dockerfile"], lambda _: NEW)
    image_updates.apply(tmp_path, report, [report.updates[1].id], "Yes, the runtime only")
    assert path.read_bytes() == before.replace(OLD, NEW, 2).replace(NEW, OLD, 1).encode()


def test_current_tagless_and_invalid_registry_digests_never_offer_updates(tmp_path: Path) -> None:
    path = tmp_path / "Dockerfile"
    path.write_text(f"FROM python:3.13@{OLD}\nFROM alpine@{OLD}\n")
    current = image_updates.audit(tmp_path, ["Dockerfile"], lambda _: OLD)
    assert not current.updates
    assert "current" in current.text
    assert "no version tag" in current.text
    invalid = image_updates.audit(tmp_path, ["Dockerfile"], lambda _: "invalid")
    assert not invalid.updates
    assert "did not return a SHA256 digest" in invalid.text


def test_discovery_covers_image_files_without_reading_ignore_files(tmp_path: Path) -> None:
    files = ["Dockerfile", "backend/Dockerfile.worker", "deploy/app.Dockerfile", "Containerfile", "deploy/compose.prod.yaml"]

    def git_lines(_: Path, *args: str) -> list[str]:
        return [*files, "Dockerfile.dockerignore", "notes.md", ".env"]

    assert image_updates.tracked(tmp_path, git_lines) == files


def test_the_audit_row_fails_when_a_pin_is_behind_and_passes_when_current(repo: Repo) -> None:
    repo.write("Dockerfile", f"FROM python:3.13@{OLD}\n")
    repo.commit()
    context = Context(repo=repo.root, profile=Profile("application", (), (), ("dockerfile",), None), env=repo.env)
    context.memo[RESOLVER] = DigestSource(_new_digest)
    assert judge_row("stack.images-current", context).finding.verdict is Verdict.FAILING
    context.memo[RESOLVER] = DigestSource(lambda _: OLD)
    assert judge_row("stack.images-current", context).finding.verdict is Verdict.PASSING
