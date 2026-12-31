from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from blueprint.concerns.gate.gate_no_ci import no_ci
from blueprint.model import Context, Profile, Verdict
from blueprint.testing import run_cli, run_exception_cli

from blueprint import render, workflow_pins

if TYPE_CHECKING:
    from blueprint.testing import Repo


def _app(repo: Repo, dockerfile: str = "deploy/Dockerfile") -> None:
    repo.write(dockerfile, "FROM scratch\nUSER 1000\n")
    repo.write("deploy/compose.yml", "services:\n  app:\n    image: ghcr.io/org/app:${IMAGE_TAG:?}\n")
    repo.write((Path(dockerfile).parent / "smoke.sh").as_posix(), "#!/bin/sh\nexit 0\n")


def _adopt(repo: Repo, *extra: str) -> subprocess.CompletedProcess[str]:
    with patch.dict("os.environ", {"PATH": repo.env["PATH"]}):
        return run_cli(
            [
                "image",
                "yes",
                "--repo",
                str(repo.root),
                "--image",
                "ghcr.io/org/app",
                "--dockerfile",
                "deploy/Dockerfile",
                "--compose",
                "deploy/compose.yml",
                "--said",
                "Yes, publish this image",
                *extra,
            ]
        )


def _judge(repo: Repo) -> Verdict:
    return no_ci(Context(repo.root, Profile("app", (), (), (), None), env=repo.env)).verdict


def test_upgrade_without_yes_preserves_an_existing_workflow(repo: Repo) -> None:
    _app(repo)
    original = "name: handwritten\njobs: {}\n"
    repo.write(".github/workflows/image.yml", original)
    before = render.parts(repo.root)
    render.write(repo.root)
    assert (repo.root / ".github/workflows/image.yml").read_text() == original
    assert not any("image-test:" in text for text in before.values())
    assert ".github/workflows/image.yml" not in before


def test_adoption_refuses_to_clobber_authored_workflow_without_recording_yes(repo: Repo) -> None:
    _app(repo)
    original = "name: handwritten\n"
    repo.write(".github/workflows/image.yml", original)
    done = _adopt(repo)
    assert done.returncode == 2
    assert "hand-written" in done.stderr
    assert not (repo.root / ".config/blueprint.toml").exists()
    assert (repo.root / ".github/workflows/image.yml").read_text() == original


@pytest.mark.parametrize(("dockerfile", "context"), [("Dockerfile", "."), ("deploy/Dockerfile", "."), ("backend/Dockerfile", "backend")])
def test_yes_renders_delivery_and_local_smoke_with_the_right_context(repo: Repo, dockerfile: str, context: str) -> None:
    _app(repo, dockerfile)
    done = _adopt(repo, "--dockerfile", dockerfile)
    assert done.returncode == 0, done.stderr
    workflow = (repo.root / ".github/workflows/image.yml").read_text()
    assert f"context: {context}\n" in workflow
    assert f"file: {dockerfile}\n" in workflow
    assert "platforms: linux/amd64" in workflow
    smoke = (Path(dockerfile).parent / "smoke.sh").as_posix()
    assert f'sh {smoke} "$IMAGE:$TAG"' in workflow
    assert "--fail-on high --only-fixed" in workflow
    assert "sha256sum --check" in workflow
    assert "sbom: true" in workflow
    assert "cache-to: type=registry" in workflow
    assert workflow.index("Smoke run") < workflow.index("Scan image") < workflow.index("Publish image") < workflow.index("Move main")
    assert "imagetools inspect" in workflow
    assert "sha-$GITHUB_SHA" in workflow
    assert "-compose:$TAG" in workflow
    local = (repo.root / ".config/blueprint/image.just").read_text()
    assert "image-test:" in local
    assert f"-f {dockerfile} {context}" in local
    assert f"sh {smoke}" in local
    assert '"image-test"' not in render.parts(repo.root)[".config/blueprint/base.just"]
    assert _judge(repo) is Verdict.PASSING
    assert not workflow_pins.problems(repo.root)
    assert render.check(repo.root) == 0
    done = subprocess.run(["actionlint", str(repo.root / ".github/workflows/image.yml")], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    repo.write(".github/workflows/image.yml", workflow + "# edited\n")
    assert _judge(repo) is Verdict.FAILING
    with pytest.raises(ModuleNotFoundError):
        render.write(repo.root)


def test_homelab_is_an_explicit_opt_in_and_extra_workflows_still_fail(repo: Repo) -> None:
    _app(repo)
    assert _adopt(repo, "--homelab-stack", "app", "--homelab-said", "Yes, deploy app").returncode == 0
    workflow = (repo.root / ".github/workflows/image.yml").read_text()
    for text in ("HOMELAB_DEPLOY_APP_ID", "inputs[run_key]", "gh run watch", "--log-failed", "commits/main"):
        assert text in workflow
    done = subprocess.run(["actionlint", str(repo.root / ".github/workflows/image.yml")], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    repo.write(".github/workflows/ci.yml", "name: ci\n")
    assert _judge(repo) is Verdict.FAILING


def test_delivery_requires_the_service_smoke_script_without_a_deploy_fallback(repo: Repo) -> None:
    _app(repo, "backend/Dockerfile")
    (repo.root / "backend/smoke.sh").unlink()
    repo.write("deploy/smoke.sh", "#!/bin/sh\nexit 0\n")
    done = _adopt(repo, "--dockerfile", "backend/Dockerfile")
    assert done.returncode == 2
    assert "backend/smoke.sh" in done.stderr
    assert not (repo.root / ".config/blueprint.toml").exists()


def test_image_yes_infers_a_root_context_for_service_dockerfiles_copying_repo_sources(repo: Repo) -> None:
    _app(repo, "backend/Dockerfile")
    repo.write("backend/package.json", "{}\n")
    repo.write("backend/Dockerfile", "FROM scratch\nCOPY backend/package.json /app/\nUSER 1000\n")
    done = _adopt(repo, "--dockerfile", "backend/Dockerfile")
    assert done.returncode == 0, done.stderr
    workflow = (repo.root / ".github/workflows/image.yml").read_text()
    assert "context: .\n" in workflow
    assert 'sh backend/smoke.sh "$IMAGE:$TAG"' in workflow


def test_image_help_changes_nothing(repo: Repo) -> None:
    assert run_cli(["image", "--help"], cwd=repo.root).returncode == 0
    assert not (repo.root / ".config").exists()


def test_adoption_pins_actionlint_by_command_and_keeps_the_repo_render_current(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _app(repo)
    monkeypatch.setenv("PATH", repo.env["PATH"])
    done = _adopt(repo)
    assert done.returncode == 0, done.stderr
    assert 'actionlint = "1.7.12"' in (repo.root / ".config/mise.toml").read_text()
    assert render.check(repo.root) == 0


def test_a_later_yes_can_enable_homelab_and_a_failed_tool_lock_retains_no_adoption(repo: Repo) -> None:
    _app(repo)
    original = repo.write(".config/blueprint.toml", '[profile]\nkind = "app"\n').read_text()
    fake = repo.bin_dir / "mise"
    fake.write_text('#!/bin/sh\necho "lock failed" >&2\nexit 1\n')
    done = _adopt(repo)
    assert done.returncode == 2, done.stderr
    assert (repo.root / ".config/blueprint.toml").read_text() == original
    assert not (repo.root / ".github/workflows/image.yml").exists()
    assert not (repo.root / ".config/mise.toml").exists()
    repo.fake_mise()
    assert _adopt(repo).returncode == 0
    assert _adopt(repo, "--homelab-stack", "app", "--homelab-said", "Yes, deploy app").returncode == 0
    assert "  deploy:\n" in (repo.root / ".github/workflows/image.yml").read_text()
    assert render.check(repo.root) == 0


def _run_block(repo: Repo, name: str) -> str:
    workflow = (repo.root / ".github/workflows/image.yml").read_text()
    step = workflow.split(f"      - name: {name}\n", 1)[1].split("      - ", 1)[0]
    block = step.split("        run: |\n", 1)[1]
    return "\n".join(line[10:] for line in block.splitlines())


def _shell(repo: Repo, script: str, **extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        cwd=repo.root,
        env={
            **repo.env,
            "IMAGE": "ghcr.io/org/app",
            "TAG": "sha-abcdef0",
            "RUNNER_TEMP": str(repo.root),
            "GITHUB_SHA": "abcdef0",
            "GITHUB_OUTPUT": str(repo.root / "outputs"),
            **extra,
        },
        capture_output=True,
        text=True,
        check=False,
    )


def test_published_tags_skip_build_and_inspection_errors_fail_closed(repo: Repo) -> None:
    _app(repo)
    assert _adopt(repo).returncode == 0
    repo.fake_tool(repo.bin_dir / "docker", "existing manifest")
    assert _shell(repo, _run_block(repo, "Find published tag")).returncode == 0
    assert "published=true" in (repo.root / "outputs").read_text()
    repo.write("outputs", "")
    fake = repo.bin_dir / "docker"
    fake.write_text('#!/bin/sh\necho "registry unavailable" >&2\nexit 1\n')
    assert _shell(repo, _run_block(repo, "Find published tag")).returncode != 0
    assert "published=false" not in (repo.root / "outputs").read_text()
    fake.write_text('#!/bin/sh\necho "manifest unknown" >&2\nexit 1\n')
    assert _shell(repo, _run_block(repo, "Find published tag")).returncode == 0
    assert "published=false" in (repo.root / "outputs").read_text()
    workflow = (repo.root / ".github/workflows/image.yml").read_text()
    for name in ("Build once with SBOM", "Smoke run", "Scan image", "Publish image"):
        step = workflow.split(f"      - name: {name}\n", 1)[1].split("      - ", 1)[0]
        assert "if: steps.tag.outputs.published == 'false'" in step
    repo.fake_tool(repo.bin_dir / "docker", "existing manifest")
    done = _shell(repo, _run_block(repo, "Publish image"))
    assert done.returncode != 0
    assert "refusing to overwrite" in done.stdout


def test_local_image_test_builds_once_passes_the_ref_and_propagates_smoke_failure(repo: Repo) -> None:
    _app(repo)
    repo.fake_tool(repo.bin_dir / "docker", "built")
    repo.write("deploy/smoke.sh", '#!/bin/sh\nprintf "%s" "$1" > smoke-ref\nexit 9\n')
    assert _adopt(repo).returncode == 0
    done = subprocess.run(["just", "image-test"], cwd=repo.root, env=repo.env, capture_output=True, text=True, check=False)
    assert done.returncode == 9, done.stderr
    assert (repo.root / "smoke-ref").read_text() == "blueprint-image-test"


def test_scan_exceptions_need_owner_yes_and_an_end_date_and_expire_at_scan_time(repo: Repo) -> None:
    _app(repo)
    assert _adopt(repo).returncode == 0
    today = date(2026, 12, 30)
    bad = run_exception_cli(
        repo.root, ["add", "override", "image.vulnerability", "--scope", "CVE-2026-1234", "--reason", "waiting", "--adr", "0044"], today
    )
    assert bad.returncode == 2
    done = run_exception_cli(
        repo.root,
        ["add", "override", "image.vulnerability", "--scope", "CVE-2026-1234", "--reason", "waiting", "--expires", "2099-01-01"],
        today,
    )
    assert done.returncode == 0, done.stderr
    render.write(repo.root)
    assert "CVE-2026-1234" not in _run_block(repo, "Scan image")
    identifier = done.stdout.split(":", 1)[0]
    done = run_exception_cli(repo.root, ["yes", identifier, "--said", "Yes, until that date"], today)
    assert done.returncode == 0, done.stderr
    render.write(repo.root)
    script = _run_block(repo, "Scan image")
    code = script.split("<<'PY'", 1)[1].split("\n", 1)[1].split("\nPY", 1)[0]
    done = _shell(repo, "python3 - <<'PY'\n" + code + "\nPY")
    assert json.loads(done.stdout)["ignore"] == [{"vulnerability": "CVE-2026-1234", "reason": "waiting"}]
    expired = code.replace("2099-01-01", "2000-01-01")
    done = _shell(repo, "python3 - <<'PY'\n" + expired + "\nPY")
    assert json.loads(done.stdout)["ignore"] == []
