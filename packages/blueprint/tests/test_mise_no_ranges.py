"""`stack.mise-no-ranges` (shelf-9g07): no mise config the repo owns, under any file name, holds `latest` or a range.

pix ran out of memory (2026-12-04) on `"npm:@openchamber/web" = "latest"` in `images/devbox/mise-config.toml`, a file `mise.toml`-only
checks never read."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "stack.mise-no-ranges"


def _verdict(repo: Repo) -> tuple[Verdict, str]:
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == ROW)
    return row.verdict, row.evidence


def test_latest_in_an_oddly_named_file_fails_and_cites_the_loop(repo: Repo) -> None:
    repo.write("images/devbox/mise-config.toml", '[tools]\n"npm:@openchamber/web" = "latest"\n')
    verdict, evidence = _verdict(repo)
    assert verdict is Verdict.FAILING
    assert "images/devbox/mise-config.toml" in evidence
    assert "npm:@openchamber/web" in evidence
    assert "npm view" in evidence  # the example: the lookup that re-entered mise through its own shim


@pytest.mark.parametrize("version", ["latest", "^1", "1.58", "~2", "", ">=3"])
def test_a_range_fails(repo: Repo, version: str) -> None:
    repo.write("mise.toml", f'[tools]\nfoo = "{version}"\n')
    assert _verdict(repo)[0] is Verdict.FAILING


def test_a_table_spec_and_a_list_are_judged_too(repo: Repo) -> None:
    repo.write(".config/mise/config.toml", '[tools]\nfoo = { version = "latest" }\nnode = ["22.1.0", "lts"]\n')
    verdict, evidence = _verdict(repo)
    assert verdict is Verdict.FAILING
    assert "foo" in evidence
    assert "node" in evidence


def test_exact_versions_pass_in_every_file(repo: Repo) -> None:
    repo.write("mise.toml", '[tools]\njust = "1.58.0"\n')
    repo.write("images/devbox/mise-config.toml", '[tools]\n"npm:x" = "2.7.2"\nbd = { version = "v1.3.1" }\n')
    assert _verdict(repo)[0] is Verdict.PASSING


def test_exact_python_pins_pass_as_tables_and_lists_in_nested_configs(repo: Repo) -> None:
    repo.write(
        "images/devbox/mise-config.toml",
        '[tools]\n"pipx:import-linter" = { version = "2.15" }\n"uv:example" = ["2", "1.2.3.4"]\n',
    )
    assert _verdict(repo)[0] is Verdict.PASSING
    repo.write("images/devbox/mise-config.toml", '[tools]\n"uv:example" = ["2.15", "2.15.*"]\n')
    assert _verdict(repo)[0] is Verdict.FAILING


def test_a_two_component_release_is_exact_only_for_a_tool_numbered_that_way(repo: Repo) -> None:
    """2026-12-15: pandoc `3.14` was rejected and `3.14.0` made `mise lock` 404 (the release is 3.14)."""
    repo.write("mise.toml", '[tools]\npandoc = "3.14"\n')
    assert _verdict(repo)[0] is Verdict.PASSING
    repo.write("mise.toml", '[tools]\npandoc = "3.14.*"\nnode = "22.1"\n')
    verdict, evidence = _verdict(repo)
    assert verdict is Verdict.FAILING
    assert "node" in evidence
    assert "pandoc" in evidence


def test_a_toml_without_a_tools_table_is_not_a_mise_config(repo: Repo) -> None:
    repo.write("settings/app.toml", '[server]\nversion = "latest"\n[tool.x]\nfoo = "latest"\n')
    repo.write("pyproject.toml", '[project]\nname = "a"\nversion = "0"\n')
    assert _verdict(repo)[0] is Verdict.NOT_APPLICABLE


def test_a_tools_table_of_something_else_is_not_read_as_versions(repo: Repo) -> None:
    repo.write("other/app.toml", "[tools]\nlist = 3\nflags = true\n")
    assert _verdict(repo)[0] is Verdict.NOT_APPLICABLE
