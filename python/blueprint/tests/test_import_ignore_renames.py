from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from python.blueprint.tests.test_inline_escapes import ESCAPE_PROJECT, based_escapes, judge_escape_settings, repo

__all__ = ["repo"]

if TYPE_CHECKING:
    from blueprint.testing import Repo


@pytest.mark.parametrize("endpoint", ["importer", "imported"])
@pytest.mark.parametrize("changed_other", [False, True])
def test_an_import_ignore_follows_only_its_renamed_endpoint(repo: Repo, endpoint: str, *, changed_other: bool) -> None:
    edge = "app.first -> app.second"
    config = '[tool.importlinter]\nroot_packages = ["app"]\n[[tool.importlinter.contracts]]\nignore_imports = ["{}"]\n'
    based_escapes(
        repo,
        {
            "pyproject.toml": ESCAPE_PROJECT + config.format(edge),
            "src/app/__init__.py": "",
            "src/app/first.py": "first = 1\n",
            "src/app/second.py": "second = 2\n",
        },
    )
    assert judge_escape_settings(repo, lock_it=True)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    name, other = ("first", "second") if endpoint == "importer" else ("second", "first")
    repo.git("mv", f"src/app/{name}.py", "src/app/renamed.py")
    edge = edge.replace(f"app.{name}", "app.renamed")
    if changed_other:
        edge = edge.replace(f"app.{other}", "app.unmoved")
    repo.write("pyproject.toml", ESCAPE_PROJECT + config.format(edge))
    code, said = judge_escape_settings(repo, lock_it=True)
    assert code == int(changed_other), said
    if not changed_other:
        assert judge_escape_settings(repo)[0] == 0


def test_an_import_ignore_cannot_change_an_unmoved_edge(repo: Repo) -> None:
    config = '[tool.importlinter]\nroot_packages = ["app"]\n[[tool.importlinter.contracts]]\nignore_imports = ["app.first -> app.{}"]\n'
    based_escapes(repo, {"pyproject.toml": ESCAPE_PROJECT + config.format("second"), "src/app/first.py": "first = 1\n"})
    assert judge_escape_settings(repo, lock_it=True)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.write("pyproject.toml", ESCAPE_PROJECT + config.format("different"))
    assert judge_escape_settings(repo)[0] == 1
    assert judge_escape_settings(repo, lock_it=True)[0] == 1
