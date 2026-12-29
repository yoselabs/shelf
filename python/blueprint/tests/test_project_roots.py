from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from blueprint.project_roots import Manifest, Workspace, grouped
from blueprint.projects import discover, roots
from hypothesis import given, settings
from hypothesis import strategies as st

if TYPE_CHECKING:
    from blueprint.testing import Repo


@pytest.mark.parametrize(
    ("manifest", "workspace", "language"),
    [
        ("pyproject.toml", '[tool.uv.workspace]\nmembers=["packages/*"]\nexclude=["packages/excluded"]\n', "python"),
        ("Cargo.toml", '[workspace]\nmembers=["packages/*"]\nexclude=["packages/excluded"]\n', "rust"),
        ("package.json", json.dumps({"workspaces": ["packages/*", "!packages/excluded"]}), "node"),
    ],
)
def test_a_workspace_groups_only_its_language_and_listed_members(repo: Repo, manifest: str, workspace: str, language: str) -> None:
    repo.write(manifest, workspace)
    for folder in ("packages/member", "packages/excluded", "nested/unlisted", "deep/a/b/c"):
        repo.write(f"{folder}/{manifest}", "{}" if language == "node" else "")
    other = "package.json" if language != "node" else "pyproject.toml"
    repo.write(f"packages/member/{other}", "{}" if other == "package.json" else "")
    found = {(root.folder, root.language): root for root in roots(repo.root)}
    workspace_root = found[".", language]
    assert workspace_root.workspace
    assert workspace_root.members == ("packages/member",)
    assert found["nested/unlisted", language].unlisted_in == "."
    assert found["packages/excluded", language].unlisted_in == "."
    assert found["deep/a/b/c", language].unlisted_in == "."
    assert found["packages/member", "node" if language != "node" else "python"].unlisted_in == ""
    assert len(found) == 5


@pytest.mark.parametrize("packages", ["packages:\n  - 'apps/*'\n  - '!apps/excluded'\n", "packages: ['apps/*', '!apps/excluded']\n"])
def test_a_pnpm_workspace_without_code_groups_members_and_respects_exclusions(repo: Repo, packages: str) -> None:
    repo.write("package.json", "{}")
    repo.write("pnpm-workspace.yaml", packages)
    repo.write("apps/member/package.json", "{}")
    repo.write("apps/excluded/package.json", "{}")
    found = roots(repo.root)
    assert [(root.folder, root.members, root.unlisted_in) for root in found] == [
        (".", ("apps/member",), ""),
        ("apps/excluded", (), "."),
    ]


def test_standalone_manifests_remain_roots_inside_other_roots_and_in_two_languages(repo: Repo) -> None:
    repo.write("pyproject.toml", "")
    repo.write("package.json", "{}")
    repo.write("nested/pyproject.toml", "")
    repo.write("packages/standalone/go.mod", "module standalone\n")
    assert [(root.folder, root.language, root.workspace, root.unlisted_in) for root in roots(repo.root)] == [
        (".", "python", False, ""),
        (".", "node", False, ""),
        ("nested", "python", False, ""),
        ("packages/standalone", "go", False, ""),
    ]
    assert [project.folder for project in discover(repo.root)] == [".", "nested"]


@pytest.mark.parametrize(
    "folder",
    ["tests/fixtures/demo", "templates/demo", "examples/demo", "vendor/demo", "dist/demo", ".mise/locks/npm-dclint/3.1.0", ".tools/demo"],
)
def test_sample_generated_and_hidden_manifests_are_not_roots(repo: Repo, folder: str) -> None:
    repo.write(f"{folder}/package.json", "{}")
    assert roots(repo.root) == ()
    assert discover(repo.root) == ()


@pytest.mark.parametrize("top", [["pyproject.toml"], []])
def test_roots_honor_explicit_skips_and_nested_eval_fixtures(repo: Repo, top: list[str]) -> None:
    for path in top:
        repo.write(path, "")
    repo.write("scratch/pyproject.toml", "")
    repo.write("evals/case/fixtures/demo/pyproject.toml", "")
    assert [root.folder for root in roots(repo.root, skip=("scratch",))] == ["."] * len(top)


@pytest.mark.parametrize(
    ("manifest", "declaration", "pnpm"),
    [
        ("pyproject.toml", "[tool.uv.workspace]\n", ""),
        ("Cargo.toml", "[workspace]\n", ""),
        ("package.json", '{"workspaces": {"packages": []}}', ""),
        ("package.json", "{}", "packages: []\n"),
    ],
)
def test_an_empty_workspace_is_still_a_root(repo: Repo, manifest: str, declaration: str, pnpm: str) -> None:
    repo.write(manifest, declaration)
    if pnpm:
        repo.write("pnpm-workspace.yaml", pnpm)
    found = roots(repo.root)
    assert len(found) == 1
    assert found[0].folder == "."
    assert found[0].workspace
    assert found[0].members == ()


@settings(derandomize=True, max_examples=80)
@given(
    st.dictionaries(
        st.tuples(st.sampled_from([".", "a", "a/b", "a/b/c", "b", "b/c"]), st.sampled_from(["python", "node", "rust", "go"])),
        st.booleans(),
        max_size=16,
    )
)
def test_grouped_partitions_every_manifest_once_and_ignores_input_order(declarations: dict[tuple[str, str], bool]) -> None:
    manifests = tuple(
        Manifest(folder, language, Workspace(("*",), ()) if workspace else None) for (folder, language), workspace in declarations.items()
    )
    found = grouped(manifests)
    projected = [(folder, root.language) for root in found for folder in (root.folder, *root.members)]
    assert len(projected) == len(set(projected))
    assert set(projected) == set(declarations)
    assert set(found) == set(grouped(tuple(reversed(manifests))))
    assert all(root.folder not in root.members for root in found)
