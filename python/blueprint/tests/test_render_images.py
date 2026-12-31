from __future__ import annotations

import fnmatch
import re
import shutil
import subprocess
import sys
import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Context, Verdict
from blueprint.runner import run

from blueprint import apply_write, coverage_lint, images_gate, receipt, receipt_record, render

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from blueprint.testing import Repo

PINNED = "FROM python:3.12-slim@sha256:" + "a" * 64 + "\n"
UNPINNED = "FROM python:3.12-slim\n"
COMPOSE = "services:\n  db:\n    image: postgres:17\n"


def test_apply_keeps_compose_receipt_attribution_after_formatting(repo: Repo) -> None:
    name = "deploy/compose.yml"
    noted = receipt_record.Recorder.begin(repo.root)
    repo.write(name, "services: {db: {image: postgres:17}}\n")
    noted.mark("layout.root-files-in-config")

    def formatter(_ctx: Context, paths: Iterable[str]) -> str:
        assert list(paths) == [name]
        repo.write(name, COMPOSE)
        return ""

    ctx = coverage_lint.context(repo.root, repo.env)
    assert apply_write.finish_writes(ctx, apply_write.Changes({}), noted, [], format_compose=formatter) == 0
    entry = receipt.load(repo.root)[name]
    assert entry.sha256 == receipt.digest(repo.root, name)
    assert entry.row == "layout.root-files-in-config"


def test_apply_formats_existing_compose_files_even_when_no_row_changed_them(repo: Repo) -> None:
    names = ("docker-compose.yml", "docker-compose.scanner.yml")
    for name in names:
        repo.write(name, "services: {db: {image: postgres:17}}\n")
    repo.commit()
    noted = receipt_record.Recorder.begin(repo.root)
    ctx = coverage_lint.context(repo.root, repo.env)
    calls: list[tuple[str, ...]] = []

    def formatter(*argv: str, timeout: float) -> subprocess.CompletedProcess[str]:
        assert timeout == 60
        calls.append(argv)
        for name in names:
            repo.write(name, COMPOSE)
        return subprocess.CompletedProcess(argv, 0, "", "")

    def format_compose(context: Context, paths: Iterable[str]) -> str:
        return images_gate.format_written(context, paths, execute=formatter)

    assert apply_write.finish_writes(ctx, apply_write.Changes({}), noted, [], format_compose=format_compose) == 0
    assert calls == [("yamlfmt", *sorted(names))]
    for name in names:
        assert (repo.root / name).read_text() == COMPOSE
        entry = receipt.load(repo.root)[name]
        assert entry.sha256 == receipt.digest(repo.root, name)
        assert entry.row == "images.format"


@pytest.mark.parametrize("configured", [False, True])
def test_apply_formats_written_compose_with_the_images_steps_formatter(repo: Repo, *, configured: bool) -> None:
    name = "deploy/compose.yml"
    repo.write(name, "services: {db: {image: postgres:17}}\n")
    if configured:
        repo.write(".config/yamlfmt.yaml", "formatter: {retain_line_breaks_single: true}\n")
    calls: list[tuple[str, ...]] = []

    def formatter(*argv: str, timeout: float) -> subprocess.CompletedProcess[str]:
        assert timeout == 60
        calls.append(argv)
        repo.write(name, COMPOSE)
        return subprocess.CompletedProcess(argv, 0, "", "")

    ctx = coverage_lint.context(repo.root, repo.env)
    assert images_gate.format_written(ctx, [name, "notes.yml", "backend/Dockerfile"], execute=formatter) == ""
    flags = ("-conf", ".config/yamlfmt.yaml") if configured else ()
    assert calls == [("yamlfmt", *flags, name)]
    assert (repo.root / name).read_text() == COMPOSE
    assert "yamlfmt" + (" -conf .config/yamlfmt.yaml" if configured else "") + " -lint" in _images(repo)


@pytest.mark.parametrize("returncode", [None, 1])
def test_apply_reports_a_compose_formatter_that_cannot_finish(repo: Repo, returncode: int | None) -> None:
    repo.write("compose.yml", COMPOSE)

    def formatter(*argv: str, timeout: float) -> subprocess.CompletedProcess[str] | None:
        assert timeout == 60
        return None if returncode is None else subprocess.CompletedProcess(argv, returncode, "", "invalid YAML")

    assert images_gate.format_written(coverage_lint.context(repo.root, repo.env), ["compose.yml"], execute=formatter)


def _steps(repo: Repo) -> list[str]:
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    line = next(line for line in base.splitlines() if line.startswith("check:"))
    return re.findall(r'"([\w-]+)"', line.split("(steps ", 1)[1].split(")", 1)[0])


def _images(repo: Repo) -> str:
    return render.parts(repo.root)[".config/blueprint/images.just"]


def test_a_repo_with_no_image_files_renders_no_images_step(repo: Repo) -> None:
    repo.write("README.md", "x\n")
    repo.commit()
    assert ".config/blueprint/images.just" not in render.parts(repo.root)
    assert "images" not in _steps(repo)


def test_a_dockerfile_renders_the_dockerfile_tools_only(repo: Repo) -> None:
    repo.write("Dockerfile", PINNED)
    repo.commit()
    images = _images(repo)
    assert "images" in _steps(repo)
    for tool in ("hadolint", "dockerfmt --check -n", "docker build --check"):
        assert tool in images
    assert "dclint" not in images
    assert "yamlfmt" not in images
    assert "blueprint.dockerfile_safety" in images


def test_a_compose_file_renders_the_compose_tools_only(repo: Repo) -> None:
    repo.write("compose.yml", COMPOSE)
    repo.commit()
    images = _images(repo)
    for tool in ("blueprint.compose_safety", "yamlfmt -lint", "blueprint.compose_schema"):
        assert tool in images
    assert "hadolint" not in images
    assert "dockerfmt" not in images
    assert "blueprint.compose_safety" in images
    assert "conftest" in images


def test_both_kinds_render_every_tool_and_name_only_what_is_present(repo: Repo) -> None:
    repo.write("Dockerfile", PINNED)
    repo.write("deploy/compose.yaml", COMPOSE)
    repo.commit()
    images = _images(repo)
    assert all(t in images for t in ("hadolint", "dockerfmt", "yamlfmt", "docker build --check", "blueprint.compose_schema"))
    assert "for t in hadolint dockerfmt docker yamlfmt" in images


def test_the_digest_pin_check_is_off_by_default_and_never_copied(repo: Repo) -> None:
    repo.write("Dockerfile", UNPINNED)
    repo.commit()
    assert "check_dockerfile_pins" not in _images(repo)


def test_image_pins_true_runs_the_check_through_the_package_entry_point(repo: Repo) -> None:
    repo.write("Dockerfile", PINNED)
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nimage-pins = true\nimage-pin-contexts = ["shelf"]\n')
    repo.commit()
    assert "uv run python -I -m blueprint.recipes.check_dockerfile_pins --context shelf" in _images(repo)


def test_the_images_defaults_name_the_image_files_and_their_configs(repo: Repo) -> None:
    repo.write("Dockerfile", PINNED)
    repo.commit()
    globs = tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])["images"]
    for glob in ("*Dockerfile*", "*compose*", "*.hadolint.yaml", "*.yamlfmt*", "mise.*"):
        assert glob in globs


def test_the_pins_row_is_not_required(repo: Repo) -> None:
    repo.write("Dockerfile", UNPINNED)
    repo.commit()
    rows = {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert rows["stack.dockerfile.dependencies"] is Verdict.NOT_APPLICABLE


def test_the_pins_row_passes_when_the_rendered_images_recipe_runs_the_check(repo: Repo) -> None:
    repo.write("Dockerfile", PINNED)
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nimage-pins = true\n')
    repo.commit()
    render.write(repo.root)
    repo.commit()
    rows = {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert rows["stack.dockerfile.dependencies"] is Verdict.PASSING


def test_the_compose_dependencies_row_passes_when_the_rendered_images_recipe_runs_compose_pins(repo: Repo) -> None:
    repo.write("compose.yml", "services:\n  db:\n    image: postgres:17@sha256:" + "a" * 64 + "\n")
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nimage-pins = true\n')
    repo.commit()
    render.write(repo.root)
    repo.commit()
    rows = {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert rows["stack.compose.dependencies"] is Verdict.PASSING


def test_the_compose_dependencies_row_passes_with_the_images_recipe_still_at_the_old_blueprint_folder(repo: Repo) -> None:
    repo.write("compose.yml", "services:\n  db:\n    image: postgres:17@sha256:" + "a" * 64 + "\n")
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nimage-pins = true\n')
    repo.write("justfile", "import '.blueprint/images.just'\ncheck:\n\tjust images\n")
    repo.write(".blueprint/images.just", "images:\n\tuv run python -I -m blueprint.compose_pins\n")
    repo.commit()
    rows = {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert rows["stack.compose.dependencies"] is Verdict.PASSING


def test_the_compose_dependencies_row_still_wants_a_pin_check_without_image_pins(repo: Repo) -> None:
    repo.write("compose.yml", COMPOSE)
    repo.commit()
    render.write(repo.root)
    repo.commit()
    rows = {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert rows["stack.compose.dependencies"] is Verdict.NOT_SET_UP


def _module(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-m", "blueprint.recipes.check_dockerfile_pins", *args], cwd=cwd, capture_output=True, text=True, check=False
    )


def test_the_entry_point_fails_an_unpinned_image_and_passes_a_pinned_one(tmp_path: Path) -> None:
    (tmp_path / "a.Dockerfile").write_text(UNPINNED)
    (tmp_path / "b.Dockerfile").write_text(PINNED)
    bad = _module("a.Dockerfile", cwd=tmp_path)
    assert bad.returncode == 1
    assert "a.Dockerfile:1" in bad.stdout
    assert _module("b.Dockerfile", cwd=tmp_path).returncode == 0


@pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
def test_the_rendered_images_part_is_valid_just(repo: Repo) -> None:
    repo.write("Dockerfile", PINNED)
    repo.write("compose.yml", COMPOSE)
    repo.commit()
    render.write(repo.root)
    done = subprocess.run(["just", "--list"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert "images" in done.stdout
    assert render.check(repo.root) == 0


def test_the_image_stack_rows_accept_what_the_render_wrote(repo: Repo) -> None:
    repo.write("Dockerfile", PINNED)
    repo.write("compose.yml", COMPOSE)
    for name, text in {".hadolint.yaml": "ignored: []\n", ".yamlfmt.yaml": "formatter: {}\n", ".dclintrc": "{}\n"}.items():
        repo.write(name, text)
    repo.commit()
    render.write(repo.root)
    repo.commit()
    rows = {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows}
    for row in (
        "dockerfile.formatter",
        "dockerfile.linter",
        "dockerfile.tests",
        "dockerfile.architecture",
        "compose.formatter",
        "compose.linter",
        "compose.types",
        "compose.tests",
        "compose.architecture",
    ):
        assert rows[f"stack.{row}"] is Verdict.PASSING, row


def test_the_pins_row_fails_when_the_check_is_named_but_the_gate_never_runs_it(repo: Repo) -> None:
    repo.write("Dockerfile", PINNED)
    repo.write("justfile", "check: lint\nlint:\n    true\nunused:\n    python -m blueprint.recipes.check_dockerfile_pins\n")
    repo.commit()
    rows = {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert rows["stack.dockerfile.dependencies"] is Verdict.FAILING


def _pin_repo(repo: Repo, *, exempt: str = "") -> None:
    repo.write("pyproject.toml", f'[project]\nname = "x"\n[tool.blueprint.gate]\nimage-pins = true\n{exempt}')
    repo.commit()


def test_image_pins_true_renders_one_compose_pin_pass_with_the_exemptions(repo: Repo) -> None:
    repo.write("compose.yml", COMPOSE)
    _pin_repo(repo, exempt='image-pin-exempt = ["ghcr.io/org/app:${IMAGE_TAG:?"]\n')
    images = _images(repo)
    assert images.count("blueprint.compose_pins") == 1
    assert '--exempt "ghcr.io/org/app:\\${IMAGE_TAG:?"' in images
    assert "shellcheck disable" not in images


def test_the_compose_pin_pass_is_off_without_image_pins(repo: Repo) -> None:
    repo.write("compose.yml", COMPOSE)
    repo.commit()
    assert "compose_pins" not in _images(repo)


def _pins(tmp_path: Path, text: str, *flags: str) -> tuple[int, str]:
    path = tmp_path / "compose.yml"
    path.write_text(text)
    done = subprocess.run(
        [sys.executable, "-I", "-m", "blueprint.compose_pins", *flags, str(path)], capture_output=True, text=True, check=False
    )
    return done.returncode, done.stdout


def test_the_compose_pin_pass_fails_an_undigested_image_and_names_it(tmp_path: Path) -> None:
    code, out = _pins(tmp_path, COMPOSE)
    assert code == 1
    assert "compose.yml:3 'postgres:17' has no @sha256" in out


def test_the_compose_pin_pass_accepts_digests_quoted_listed_and_commented(tmp_path: Path) -> None:
    pinned = "postgres:17@sha256:" + "a" * 64
    text = f'services:\n  db:\n    image: {pinned} # why\n  web:\n    image: "{pinned}"\n# image: ignored:1\n'
    assert _pins(tmp_path, text)[0] == 0


def test_the_compose_pin_pass_honours_the_exemption_by_prefix_only(tmp_path: Path) -> None:
    own = "services:\n  app:\n    image: ghcr.io/org/app:${IMAGE_TAG:?set}\n  db:\n    image: postgres:17\n"
    code, out = _pins(tmp_path, own, "--exempt", "ghcr.io/org/app:${IMAGE_TAG:?")
    assert code == 1
    assert "app" not in out
    assert "postgres:17" in out


def test_a_digest_must_be_64_hex_at_the_end(tmp_path: Path) -> None:
    assert _pins(tmp_path, "services:\n  a:\n    image: x:1@sha256:abc\n")[0] == 1


_PY_CONFIGS = {
    ".config/hadolint.yaml": "hadolint -c .config/hadolint.yaml",
    ".config/yamlfmt.yaml": "yamlfmt -conf .config/yamlfmt.yaml -lint",
}


def test_a_config_in_dot_config_is_passed_to_its_tool_by_flag(repo: Repo) -> None:
    repo.write("Dockerfile", PINNED)
    repo.write("compose.yml", COMPOSE)
    for name in _PY_CONFIGS:
        repo.write(name, "{}\n")
    repo.commit()
    images = _images(repo)
    for flagged in _PY_CONFIGS.values():
        assert flagged in images


def test_a_repo_with_its_config_at_the_root_renders_no_flag(repo: Repo) -> None:
    repo.write("Dockerfile", PINNED)
    repo.write("compose.yml", COMPOSE)
    repo.write(".hadolint.yaml", "ignored: []\n")
    repo.commit()
    images = _images(repo)
    assert "hadolint -c" not in images
    assert "yamlfmt -conf" not in images
    assert "dclint -c" not in images


def test_the_images_inputs_include_the_configs_in_dot_config(repo: Repo) -> None:
    repo.write("Dockerfile", PINNED)
    repo.commit()
    globs = tomllib.loads(render.parts(repo.root)[render.INPUTS_PART])["images"]
    assert any(fnmatch.fnmatch(".config/hadolint.yaml", g) for g in globs)
    assert any(fnmatch.fnmatch(".config/yamlfmt.yaml", g) for g in globs)


def test_image_files_under_deploy_are_found_and_named_by_path(repo: Repo) -> None:
    repo.write("deploy/Dockerfile", PINNED)
    repo.write("deploy/compose.yml", COMPOSE)
    repo.commit()
    images = _images(repo)
    for tool in ("hadolint", "yamlfmt", "docker build --check", "blueprint.compose_schema"):
        assert tool in images
    assert "images" in _steps(repo)


def test_the_build_check_resolves_context_through_the_shared_placement_function(repo: Repo) -> None:
    repo.write("deploy/Dockerfile", PINNED)
    repo.commit()
    assert 'ctx=$(uv run python -I -m blueprint.image_placement "$f")' in _images(repo)


def test_compose_gate_no_longer_runs_or_requires_dclint(repo: Repo) -> None:
    repo.write("compose.yml", COMPOSE)
    repo.write(".config/dclintrc.json", "{}\n")
    repo.commit()
    assert "dclint" not in _images(repo)
