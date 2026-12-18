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


def test_a_scalar_entry_does_not_hide_the_entries_beside_it(repo: Repo) -> None:
    repo.write("mise.toml", '[tools]\nretries = 1\nfoo = "latest"\n')
    verdict, evidence = _verdict(repo)
    assert verdict is Verdict.FAILING
    assert "foo" in evidence
    assert "retries" not in evidence


@pytest.mark.parametrize(
    "version",
    ["\uff11.\uff12.\uff13", "1.2.3 || 2", "1.2.3,", "vv1.2.3", "V1.2.3", "v.1.2.3", "v1.2", "1.2.3-", "1.2.3 ", "1.2.3*", "1.2.3~x"],
)
def test_a_version_is_exact_only_as_a_whole_string(repo: Repo, version: str) -> None:
    repo.write("mise.toml", f'[tools]\nfoo = "{version}"\n')
    assert _verdict(repo)[0] is Verdict.FAILING


@pytest.mark.parametrize("version", ["1.2.3", "v1.2.3", "4.7.2-stable", "1.2.3+build.5", "1.2.3.4", "10.0.100-preview.1"])
def test_a_release_with_a_label_is_exact(repo: Repo, version: str) -> None:
    repo.write("mise.toml", f'[tools]\nfoo = "{version}"\n')
    assert _verdict(repo)[0] is Verdict.PASSING


@pytest.mark.parametrize("spec", ["{ version = 1 }", "{ version = 1.5 }", "{ version = true }", "{ bin = 'x' }", "[1, 2]", "[3.4]"])
def test_a_non_string_version_is_not_exact(repo: Repo, spec: str) -> None:
    repo.write("mise.toml", f"[tools]\nfoo = {spec}\n")
    assert _verdict(repo)[0] is Verdict.FAILING
