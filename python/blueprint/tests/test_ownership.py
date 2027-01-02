from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from blueprint.engine.ownership import Part, manifests, owned, owner, owner_from, parts, parts_from
from blueprint.engine.ownership import roots as ownership_roots
from blueprint.model_walk import walk_cache
from blueprint.projects import PROJECT_FILES, discover, fixture_roots, roots, workspaces
from blueprint.stacks.node.discovery import PROJECT_FILE, workspace_from

if TYPE_CHECKING:
    from blueprint.testing import Repo


def test_historical_discovery_matches_live_discovery(repo: Repo) -> None:
    files = {
        "pnpm-workspace.yaml": "packages: [frontend, frontend/e2e, 'apps/*', '!apps/excluded']\n",
        "frontend/package.json": '{"name":"frontend"}',
        "frontend/e2e/package.json": '{"name":"e2e"}',
        "apps/excluded/package.json": '{"name":"excluded"}',
    }
    for path, text in files.items():
        repo.write(path, text)
    historical = parts_from(tuple(files), files.get, (PROJECT_FILE,), workspace_from)
    live = parts(repo.root, (PROJECT_FILE,), lambda folder: workspace_from(folder.relative_to(repo.root).as_posix(), files.get))
    assert (
        historical
        == live
        == (
            Part("apps/excluded", "node", ""),
            Part("frontend", "node", "."),
            Part("frontend/e2e", "node", "."),
        )
    )
    assert owned(live[1], ("frontend/a.ts", "frontend/e2e/b.ts"), live) == ("frontend/a.ts",)


def test_nested_and_excluded_members_retain_ownership(repo: Repo) -> None:
    repo.write("pnpm-workspace.yaml", "packages: [frontend, frontend/e2e, 'apps/*', '!apps/excluded']\n")
    for folder in ("frontend", "frontend/e2e", "apps/excluded"):
        repo.write(f"{folder}/package.json", '{"name":"app"}')
    found = ownership_roots(repo.root, (PROJECT_FILE,), workspaces)
    assert [(r.folder, r.members, r.workspace, r.unlisted_in) for r in found] == [
        (".", ("frontend", "frontend/e2e"), True, ""),
        ("apps/excluded", (), False, "."),
    ]


@pytest.mark.parametrize("package", ['{"dependencies":{"react":"1"}}', '{"scripts":{"start":"node src/app.js"}}'])
def test_nameless_runtime_manifests_are_node_parts(repo: Repo, package: str) -> None:
    repo.write("web/package.json", package)
    assert parts(repo.root, (PROJECT_FILE,), workspaces) == (Part("web", "node", ""),)


def test_settings_only_manifests_stay_out_of_the_node_parts(repo: Repo) -> None:
    repo.write("package.json", '{"private":true,"devDependencies":{"vitest":"1"}}')
    repo.write("vitest.config.ts", "export default {};")
    assert parts(repo.root, (PROJECT_FILE,), workspaces) == ()


def test_node_samples_below_other_stacks_are_not_parts(repo: Repo) -> None:
    repo.write("python/pyproject.toml", '[project]\nname="python"\n')
    repo.write("python/tests/fixtures/sample/package.json", '{"name":"sample"}')
    assert parts(repo.root, (PROJECT_FILE,), workspaces) == ()


def test_declared_fallback_keeps_manifestless_parts_and_deduplicates_discovered_parts(repo: Repo) -> None:
    repo.write("frontend/package.json", '{"name":"frontend"}')
    fallback = (Part("frontend", "node", "old"), Part("python/static-kit", "node", ""))
    assert parts(repo.root, PROJECT_FILES, workspaces, declared=fallback) == (
        Part("frontend", "node", ""),
        Part("python/static-kit", "node", ""),
    )


def test_python_discovery_is_unchanged(repo: Repo) -> None:
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers=["packages/*"]\n')
    repo.write("packages/member/pyproject.toml", '[project]\nname="member"\n')
    repo.write("a/b/c/d/pyproject.toml", '[project]\nname="deep"\n')
    assert [(root.folder, root.members) for root in roots(repo.root)] == [(".", ("packages/member",)), ("a/b/c/d", ())]
    assert [(p.folder, p.workspace) for p in discover(repo.root)] == [(".", ""), ("packages/member", ".")]
    assert parts(repo.root, PROJECT_FILES, workspaces) == (
        Part("a/b/c/d", "python", ""),
        Part("packages/member", "python", "."),
    )


@pytest.mark.parametrize("filename", ["package.json", "pyproject.toml"])
def test_broken_project_files_name_the_file(repo: Repo, filename: str) -> None:
    repo.write(f"app/{filename}", "{broken")
    with pytest.raises(ValueError, match=r"app/.*: invalid project file:"):
        parts(repo.root, PROJECT_FILES, workspaces)


@pytest.mark.parametrize("folder", ["a/b/c/d", "examples/demo", "packages/standalone"])
def test_parts_have_no_depth_or_folder_name_limit(repo: Repo, folder: str) -> None:
    repo.write(f"{folder}/pyproject.toml", '[project]\nname = "app"\n')
    assert parts(repo.root, PROJECT_FILES, workspaces) == (Part(folder, "python", ""),)


@pytest.mark.parametrize(
    ("path", "text"),
    [
        (".hidden/app/pyproject.toml", '[project]\nname = "app"\n'),
        ("app/.hidden/pyproject.toml", '[project]\nname = "app"\n'),
        ("tests/fixtures/app/pyproject.toml", '[project]\nname = "app"\n'),
        ("app/tests/fixtures/sample/pyproject.toml", '[project]\nname = "sample"\n'),
        ("app/evals/case/fixtures/sample/pyproject.toml", '[project]\nname = "sample"\n'),
        ("pyproject.toml", "[tool.ruff]\nline-length = 140\n"),
        ("package.json", '{"type": "module"}'),
    ],
)
def test_hidden_sample_and_settings_only_manifests_are_not_parts(repo: Repo, path: str, text: str) -> None:
    if path.startswith("app/"):
        repo.write("app/pyproject.toml", '[project]\nname = "app"\n')
    repo.write(path, text)
    assert parts(repo.root, PROJECT_FILES, workspaces) == ((Part("app", "python", ""),) if path.startswith("app/") else ())


@pytest.mark.parametrize("root", ["project", "settings"])
def test_workspace_members_record_their_workspace_without_requiring_a_root_part(repo: Repo, root: str) -> None:
    root_project = root == "project"
    repo.write(
        "python/pyproject.toml",
        ('[project]\nname = "root"\n' if root_project else "")
        + '[tool.uv.workspace]\nmembers = ["packages/*"]\nexclude = ["packages/excluded"]\n',
    )
    for folder in ("member", "excluded"):
        repo.write(f"python/packages/{folder}/pyproject.toml", f'[project]\nname = "{folder}"\n')
    repo.write("frontend/package.json", json.dumps({"name": "root"} if root_project else {"type": "module"}))
    repo.write("frontend/pnpm-workspace.yaml", "packages:\n  - 'apps/*'\n  - '!apps/excluded'\n")
    for folder in ("member", "excluded"):
        repo.write(f"frontend/apps/{folder}/package.json", json.dumps({"name": folder}))
    found = {(part.folder, part.language): part.workspace for part in parts(repo.root, PROJECT_FILES, workspaces)}
    expected = {
        ("python/packages/member", "python"): "python",
        ("python/packages/excluded", "python"): "",
        ("frontend/apps/member", "node"): "frontend",
        ("frontend/apps/excluded", "node"): "",
    }
    if root_project:
        expected.update({("python", "python"): "", ("frontend", "node"): ""})
    assert found == expected


def test_cargo_and_go_manifests_always_mark_parts(repo: Repo) -> None:
    repo.write("Cargo.toml", '[workspace]\nmembers = ["crates/*"]\n')
    repo.write("crates/core/Cargo.toml", "")
    repo.write("tools/go.mod", "module tools\n")
    assert parts(repo.root, PROJECT_FILES, workspaces) == (
        Part(".", "rust", ""),
        Part("crates/core", "rust", "."),
        Part("tools", "go", ""),
    )


def test_a_workspace_without_a_root_project_file_still_lists_its_parts(repo: Repo) -> None:
    repo.write("pnpm-workspace.yaml", "packages: ['apps/*']\n")
    repo.write("apps/web/package.json", '{"name": "web"}')
    assert parts(repo.root, PROJECT_FILES, workspaces) == (Part("apps/web", "node", "."),)


def test_nested_parts_own_only_their_deepest_files(repo: Repo) -> None:
    for folder in ("frontend", "frontend/e2e"):
        repo.write(f"{folder}/package.json", json.dumps({"name": folder}))
    found = parts(repo.root, PROJECT_FILES, workspaces)
    frontend, e2e = found
    files = ["README.md", "frontend/app.ts", "frontend/e2e/test.ts", "frontend-other/app.ts"]
    assert owner("frontend/e2e/test.ts", found) == e2e
    assert owner("README.md", found) is None
    assert owner("frontend-other/app.ts", found) is None
    assert owned(frontend, files, found) == ("frontend/app.ts",)
    assert owned(e2e, files, found) == ("frontend/e2e/test.ts",)


def test_a_root_part_owns_leftovers_and_skips_are_respected(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "root"\n')
    repo.write("scratch/package.json", '{"name": "scratch"}')
    found = parts(repo.root, PROJECT_FILES, workspaces, skip=("scratch",))
    assert found == (Part(".", "python", ""),)
    assert owner("README.md", found) == found[0]
    assert owned(found[0], ("README.md",), found) == ("README.md",)


def test_raw_manifests_preserve_legacy_project_results_and_share_the_walk(repo: Repo) -> None:
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    repo.write("packages/member/pyproject.toml", '[project]\nname = "member"\n')
    repo.write("examples/demo/package.json", '{"name": "demo"}')
    with walk_cache():
        raw = manifests(repo.root, PROJECT_FILES)
        assert manifests(repo.root, PROJECT_FILES) is raw
        assert {(manifest.folder, manifest.language) for manifest in raw} == {
            (".", "python"),
            ("packages/member", "python"),
            ("examples/demo", "node"),
        }
        assert [(root.folder, root.members) for root in roots(repo.root)] == [(".", ("packages/member",))]
        assert [(project.folder, project.workspace) for project in discover(repo.root)] == [(".", ""), ("packages/member", ".")]
        assert fixture_roots(repo.root) == (".", "packages/member")
        assert {(part.folder, part.workspace) for part in parts(repo.root, PROJECT_FILES, workspaces)} == {
            ("packages/member", "."),
            ("examples/demo", ""),
        }


def test_legacy_projects_still_filter_folders_before_parsing_and_keep_the_depth_limit(repo: Repo) -> None:
    repo.write("examples/demo/package.json", "{broken")
    repo.write("a/b/c/d/pyproject.toml", '[project]\nname = "deep"\n')
    assert [root.folder for root in roots(repo.root)] == ["a/b/c/d"]
    assert discover(repo.root) == ()
    assert fixture_roots(repo.root) == ()


def test_owner_lookup_cost_depends_on_depth_not_part_count() -> None:
    indexed = {f"part{i}": Part(f"part{i}", "node", "") for i in range(1000)}
    calls: list[str] = []

    def lookup(folder: str) -> Part | None:
        calls.append(folder)
        return indexed.get(folder)

    for i in range(300):
        assert owner_from(f"part7/src/generated/file{i}.ts", lookup) == indexed["part7"]
    assert len(calls) == 1200


@pytest.mark.parametrize("path", ["outer/../file.ts", "./outer//file.ts", "outer/./file.ts"])
def test_owner_preserves_lexical_path_ownership(path: str) -> None:
    parent = Part("outer", "node", "")
    assert owner(path, (Part(".", "node", ""), parent)) == parent


def test_part_discovery_memo_expires_with_the_walk_snapshot(repo: Repo) -> None:
    repo.write("first/package.json", '{"name":"first"}')
    with walk_cache():
        first = parts(repo.root, (PROJECT_FILE,), workspaces)
        assert parts(repo.root, (PROJECT_FILE,), workspaces) is first
    repo.write("second/package.json", '{"name":"second"}')
    with walk_cache():
        assert [part.folder for part in parts(repo.root, (PROJECT_FILE,), workspaces)] == ["first", "second"]


@pytest.mark.parametrize("folder", ["./outer/", "outer//", "/outer/", "//outer/"])
def test_owner_normalizes_part_folders_once(folder: str) -> None:
    part = Part(folder, "node", "")
    path = f"{folder}file.ts"
    assert owner(path, (part,)) == part
    assert owned(part, (path,), (part,)) == (path,)
