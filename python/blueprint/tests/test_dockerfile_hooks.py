from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

from blueprint import apply, hook_config

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "hooks.dockerfiles-only"
_FILES = r"(^|/)(Dockerfile|Containerfile)|\.Dockerfile$"


@pytest.mark.parametrize("where", [hook_config.ROOT, hook_config.MOVED])
@pytest.mark.parametrize(
    "exclude",
    ["", "    exclude: ^vendor/ # keep this\n", "    exclude: '^vendor/' # keep this\n", '    exclude: "^vendor/" # keep this\n'],
)
def test_apply_repairs_dockerfile_hooks_without_touching_comments_or_other_hooks(repo: Repo, where: str, exclude: str) -> None:
    other = "  - id: mine\n    entry: my-check\n    language: system\n    files: Dockerfile\n"
    hooks = "".join(
        f"  - id: {tool}\n    # keep the Dockerfile comment\n    entry: {tool}\n    language: system\n    files: {_FILES}\n{exclude}"
        for tool in ("hadolint", "dockerfmt")
    )
    before = "repos:\n- repo: local\n  hooks:\n" + hooks + other
    repo.write(where, before)
    rows = {r.id: r for r in run(repo.root, concern="hooks", env=repo.env).rows}
    assert rows[_ROW].verdict is Verdict.FAILING
    assert _ROW in apply.fixes(repo.root, repo.env, list(rows.values()))
    shown = apply.apply(repo.root, _ROW, yes=False, env=repo.env)
    assert "dockerignore" in shown.diff
    assert (repo.root / where).read_text() == before
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    after = (repo.root / where).read_text()
    assert other in after
    assert after.count(f"files: {_FILES}\n") == 2
    assert after.count("# keep the Dockerfile comment") == 2
    if exclude:
        assert after.count("# keep this") == 2
    exclusions = re.findall(r"exclude: (.+?)(?: #.*)?$", after, re.MULTILINE)
    assert len(exclusions) == 2
    for raw in exclusions:
        pattern = str(json.loads(raw)) if raw.startswith('"') else raw.strip("'")
        assert re.search(pattern, "backend/Dockerfile.dockerignore")
        assert re.search(pattern, "Dockerfile.server.dockerignore")
        assert not re.search(pattern, "backend/Dockerfile.server")
        if exclude:
            assert re.search(pattern, "vendor/Dockerfile")
    assert not apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied


def test_safe_dockerfile_hooks_are_unchanged(repo: Repo) -> None:
    text = f"repos:\n- repo: local\n  hooks:\n  - id: hadolint\n    files: {_FILES}\n    exclude: \\.dockerignore$\n"
    repo.write(hook_config.MOVED, text)
    assert not apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    assert (repo.root / hook_config.MOVED).read_text() == text


@pytest.mark.parametrize("gap", ["", "\n"])
@pytest.mark.parametrize("ending", ["", "\n"])
def test_remote_hook_without_an_entry_gets_its_exclusion_after_the_id(repo: Repo, gap: str, ending: str) -> None:
    text = f"repos:\n- repo: https://example.com/lint\n  rev: v1\n  hooks:\n{gap}  - id: hadolint{ending}"
    repo.write(hook_config.MOVED, text)
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    assert (repo.root / hook_config.MOVED).read_text() == text.replace("id: hadolint", "id: hadolint\n    exclude: \\.dockerignore$")


def test_identical_hook_blocks_each_get_one_exclusion(repo: Repo) -> None:
    text = "repos:\n- repo: local\n  hooks:\n" + f"  - id: hadolint\n    files: {_FILES}\n" * 2
    repo.write(hook_config.MOVED, text)
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    assert (repo.root / hook_config.MOVED).read_text() == text.replace("id: hadolint", "id: hadolint\n    exclude: \\.dockerignore$")


@pytest.mark.parametrize("exclude", ["'(?x)^vendor/ # regex comment'", "| # retained\n      (?x)\n      ^vendor/ # regex comment"])
def test_existing_verbose_exclusions_keep_their_meaning(repo: Repo, exclude: str) -> None:
    text = f"repos:\n- repo: local\n  hooks:\n  - id: hadolint\n    files: {_FILES}\n    exclude: {exclude}\n    language: system\n"
    repo.write(hook_config.MOVED, text)
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    after = (repo.root / hook_config.MOVED).read_text()
    raw = re.search(r"exclude: (\"(?:\\.|[^\"\\])*\")", after)
    assert raw is not None
    pattern = str(json.loads(raw[1]))
    assert re.search(pattern, "vendor/Dockerfile")
    assert re.search(pattern, "backend/Dockerfile.dockerignore")
    assert "    language: system\n" in after
    assert not apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
