"""Read-only shelf migration discovery across project manifests."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint import shelf_sources
from blueprint.shelf_discovery import discover as _discover

if TYPE_CHECKING:
    from pathlib import Path

URL = "https://github.com/yoselabs/shelf"
TARGET = "blueprint-v0.43.10"


def discover(repo_root, target_tag):
    entries = _discover(repo_root, target_tag)
    assert len({entry.id for entry in entries}) == len(entries)
    return entries


def source(name: str, tag: str = "blueprint-v0.30.0") -> str:
    return f'{name} = {{ git = "{URL}", tag = "{tag}", subdirectory = "packages/{name}" }}\n'


@pytest.fixture
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("discovery attempted a subprocess or network call")

    for name in ("Popen", "run", "call", "check_call", "check_output"):
        monkeypatch.setattr(subprocess, name, forbidden)
    for name in ("socket", "create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, forbidden)


def test_discovers_root_backend_and_workspace_without_writes(tmp_path: Path, offline) -> None:
    root = tmp_path / "pyproject.toml"
    root.write_text(
        '[tool.uv.workspace]\nmembers = ["packages/*", "backend"]\n[tool.uv.sources]\n' + source("any-agent") + source("lean-wire")
    )
    backend = tmp_path / "backend/pyproject.toml"
    backend.parent.mkdir()
    backend.write_text("[tool.uv.sources]\n" + source("verbs") + source("any-stt"))
    member = tmp_path / "packages/lib/pyproject.toml"
    member.parent.mkdir(parents=True)
    member.write_text("[tool.uv.sources]\n" + source("any-llm"))
    before = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    entries = discover(tmp_path, TARGET)
    assert len(entries) == 5
    assert {e.project for e in entries} == {".", "backend", "packages/lib"}
    assert all(e.kind == "dependency" and e.status == "ready" for e in entries)
    assert all(e.before == "blueprint-v0.30.0" and e.after == TARGET for e in entries)
    assert all(e.requires_approval and e.decision_id and e.reason for e in entries)
    assert {e.selector for e in entries} == {f"tool.uv.sources.{n}.tag" for n in ("any-agent", "lean-wire", "verbs", "any-stt", "any-llm")}
    assert len({e.id for e in entries}) == len(entries)
    assert entries == discover(tmp_path, TARGET)
    assert before == {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


def test_held_removed_source_blocks_target_even_with_uniform_held_tag(tmp_path: Path, offline) -> None:
    text = "[tool.uv.sources]\n" + source("argparse-mcp", "argparse-mcp-v0.1.0")
    (tmp_path / "pyproject.toml").write_text(text)
    entries = discover(tmp_path, TARGET)
    gone = next(e for e in entries if "removed" in e.reason)
    assert gone.status == "blocked"
    assert gone.before == "argparse-mcp-v0.1.0"
    assert all(word in gone.reason for word in ("argparse-mcp", "0.32.0", "verbs", "API migration"))
    assert "does not authorize" in gone.reason


@pytest.mark.parametrize(
    "text,reason",
    [
        ("[tool.uv.sources]\n" + source("any-agent") + source("verbs", "other"), "mixed tags"),
        ('[tool.uv.sources]\nany-agent = { git = "' + URL + '", tag = "old", rev = "sha" }', "rev"),
        ('[tool.uv.sources]\nany-agent = { git = "' + URL + '", tag = "old", branch = "main" }', "branch"),
        ('[tool.uv.sources]\nany-agent = [{ git = "' + URL + '", tag = "old", marker = "sys_platform == \'linux\'" }]', "conditional"),
        ('[tool.uv.sources]\nany-agent = { git = "' + URL + '", tag = "old", marker = "sys_platform == \'linux\'" }', "conditional"),
        ("[tool.uv]\nsources = []", "table"),
        ('[tool.uv.sources]\nany-agent = {git = "https://github.com/yoselabs/shelf"\n', "TOML"),
    ],
)
def test_unsupported_sources_block_without_resolution(tmp_path: Path, offline, text: str, reason: str) -> None:
    (tmp_path / "pyproject.toml").write_text(text)
    assert any(e.status == "blocked" and reason in e.reason for e in discover(tmp_path, TARGET))


@pytest.mark.parametrize(
    "table,key",
    [
        ("project", "dependencies"),
        ("project.optional-dependencies", "web"),
        ("dependency-groups", "dev"),
        ("tool.uv", "override-dependencies"),
    ],
)
def test_removed_requirement_occurrences_keep_selectors_and_original_text(tmp_path: Path, offline, table: str, key: str) -> None:
    requirement = "Argparse_MCP[cli]>=0.1; python_version >= '3.12'"
    (tmp_path / "pyproject.toml").write_text(f'[{table}]\n{key} = ["{requirement}", "unrelated"]\n')
    entries = discover(tmp_path, TARGET)
    assert len(entries) == 1
    entry = entries[0]
    assert entry.selector == f"{table}.{key}[0]"
    assert entry.before == requirement
    assert entry.status == "blocked"
    assert "verbs" in entry.reason


@pytest.mark.parametrize("collision", [False, True])
def test_rename_proposes_normalized_name_and_blocks_collision(tmp_path: Path, offline, collision: bool) -> None:
    deps = '"Any_Gate[pytest]"' + (', "Gate.Runner"' if collision else "")
    (tmp_path / "pyproject.toml").write_text(f"[project]\ndependencies = [{deps}]\n[tool.uv.sources]\n" + source("Any_Gate"))
    entries = discover(tmp_path, TARGET)
    proposals = [e for e in entries if e.reason.startswith("any-gate was renamed")]
    assert len(proposals) == 2
    assert all(e.status == ("blocked" if collision else "ready") for e in proposals)
    assert {e.after for e in proposals} == {"gate-runner", "gate-runner[pytest]"}
    assert all("collision" in e.reason for e in proposals) if collision else all("proposal" in e.reason for e in proposals)


def test_a_deleted_shim_is_named_by_the_rename_map(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["settings-base>=0.4"]\n[tool.uv.sources]\n' + source("settings-base")
    )
    entries = discover(tmp_path, TARGET)
    assert {e.after for e in entries if e.reason.startswith("settings-base was renamed")} == {"layered-config", "layered-config>=0.4"}


def test_matches_repository_identity_without_false_positive(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text(
        "[tool.uv.sources]\n" + source("any-agent").replace(URL, URL + ".git") + source("foreign").replace(URL, URL + "-other")
    )
    entries = discover(tmp_path, TARGET)
    assert len(entries) == 1
    assert entries[0].selector == "tool.uv.sources.any-agent.git"
    assert entries[0].status == "blocked"


def test_discovery_does_not_change_checkpoint_messages(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("argparse-mcp", "held"))
    assert shelf_sources.problems({"tool": {"uv": {"sources": {"argparse-mcp": {"git": URL, "tag": "held"}}}}}) == [
        "argparse-mcp was removed at 0.32.0 (use verbs): holding it at its own tag works until you move off it",
    ]
    assert discover(tmp_path, TARGET)[0].status == "blocked"


def test_rename_entries_have_unique_identities_and_exact_before_values(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("any-gate"))
    entries = discover(tmp_path, TARGET)
    assert len({e.id for e in entries}) == len(entries)
    rename = next(e for e in entries if e.after == "gate-runner")
    assert rename.selector == "tool.uv.sources.any-gate"
    assert rename.before == "any-gate"


def test_direct_git_requirement_is_reported_without_a_source_table(tmp_path: Path, offline) -> None:
    requirement = f"any-agent @ git+{URL}@blueprint-v0.30.0#subdirectory=packages/any-agent"
    (tmp_path / "pyproject.toml").write_text(f'[project]\ndependencies = ["{requirement}"]')
    entries = discover(tmp_path, TARGET)
    assert len(entries) == 1
    assert entries[0].status == "blocked"
    assert entries[0].before == requirement
    assert "direct Git requirement" in entries[0].reason


def test_override_repin_blocks_and_retains_requirement(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv]\noverride-dependencies = ["ANY_AGENT>=1"]\n[tool.uv.sources]\n' + source("any-agent")
    )
    entry = next(e for e in discover(tmp_path, TARGET) if e.selector.startswith("tool.uv.override-dependencies"))
    assert entry.status == "blocked"
    assert entry.before == "ANY_AGENT>=1"


def test_rename_collision_in_foreign_source_is_blocked(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("any-gate") + 'Gate_Runner = { path = "local" }')
    assert next(e for e in discover(tmp_path, TARGET) if "renamed" in e.reason).status == "blocked"


def test_removed_requirement_blocks_even_when_current_checkpoint_passes(tmp_path: Path, offline) -> None:
    text = '[project]\ndependencies = ["argparse-mcp"]\n[tool.uv.sources]\n' + source("any-agent")
    (tmp_path / "pyproject.toml").write_text(text)
    assert shelf_sources.problems(tomllib.loads(text)) == []
    blockers = [e for e in discover(tmp_path, TARGET) if e.status == "blocked"]
    assert len(blockers) == 1
    assert "removed at 0.32.0 (use verbs)" in blockers[0].reason


@pytest.mark.parametrize("folder", ["apps/services/python/server", "packages/unlisted"])
def test_reads_manifests_beyond_project_discovery_limits(tmp_path: Path, offline, folder: str) -> None:
    manifest = tmp_path / folder / "pyproject.toml"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('[project]\ndependencies = ["argparse-mcp"]')
    entries = discover(tmp_path, TARGET)
    assert len(entries) == 1
    assert entries[0].file == f"{folder}/pyproject.toml"
    assert entries[0].project == folder
    assert entries[0].status == "blocked"


def test_symlinked_manifest_with_shelf_bytes_is_blocked(tmp_path: Path, offline) -> None:
    target = tmp_path / "external.toml"
    target.write_text("[tool.uv.sources]\n" + source("any-agent"))
    (tmp_path / "pyproject.toml").symlink_to(target)
    entries = discover(tmp_path, TARGET)
    assert len(entries) == 1
    assert entries[0].status == "blocked"
    assert "symlinked manifest" in entries[0].reason


@pytest.mark.parametrize("folder", [".git", ".venv", ".hidden", "node_modules", "build", "dist", "__pycache__"])
def test_ignores_generated_and_hidden_directories(tmp_path: Path, offline, folder: str) -> None:
    manifest = tmp_path / folder / "pyproject.toml"
    manifest.parent.mkdir()
    manifest.write_text("invalid TOML[")
    assert discover(tmp_path, TARGET) == ()


def test_does_not_follow_symlinked_directories(tmp_path: Path, offline) -> None:
    target = tmp_path / ".hidden"
    target.mkdir()
    (target / "pyproject.toml").write_text("invalid TOML[")
    (tmp_path / "linked").symlink_to(target, target_is_directory=True)
    assert discover(tmp_path, TARGET) == ()


def test_already_at_target_has_no_ready_or_noop_entries(tmp_path: Path, offline) -> None:
    text = '[project]\ndependencies = ["any-agent[cli]>=1"]\n[tool.uv.sources]\n' + source("any-agent", TARGET)
    (tmp_path / "pyproject.toml").write_text(text)
    assert discover(tmp_path, TARGET) == ()


@pytest.mark.parametrize(
    "table,key", [("tool.uv", "dev-dependencies"), ("tool.uv", "constraint-dependencies"), ("build-system", "requires")]
)
@pytest.mark.parametrize("name", ["argparse-mcp", "any-gate"])
def test_reads_additional_requirement_tables(tmp_path: Path, offline, table: str, key: str, name: str) -> None:
    (tmp_path / "pyproject.toml").write_text(f'[{table}]\n{key} = ["{name}"]')
    (entry,) = discover(tmp_path, TARGET)
    assert entry.selector == f"{table}.{key}[0]"
    assert entry.status == ("blocked" if name == "argparse-mcp" else "ready")


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/YoseLabs/Shelf",
        URL + ".git",
        URL + "/",
        URL + ".git/",
        "http://github.com/yoselabs/shelf",
        "https://www.github.com/yoselabs/shelf",
        "ssh://git@github.com/yoselabs/shelf.git",
        "git@github.com:yoselabs/shelf.git",
    ],
)
def test_noncanonical_shelf_url_is_an_explicit_spelling_blocker(tmp_path: Path, offline, url: str) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("any-agent").replace(URL, url))
    entries = discover(tmp_path, TARGET)
    entry = next(e for e in entries if e.selector.endswith(".git"))
    assert entry.before == url
    assert entry.after == URL
    assert entry.status == "blocked"
    assert "spelling differs from the one policy spelling" in entry.reason
    assert "uv lock will fail on conflicting sources" in entry.reason
    assert not any(e.status == "ready" for e in entries)


def test_direct_git_requirement_without_spaces_is_blocked(tmp_path: Path, offline) -> None:
    requirement = f"any-agent@git+{URL}@tag"
    (tmp_path / "pyproject.toml").write_text(f'[project]\ndependencies = ["{requirement}"]')
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"
    assert "direct Git requirement" in entry.reason


def test_held_removed_package_is_not_counted_as_a_second_tag(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("any-agent") + source("argparse-mcp", "argparse-mcp-v0.1.0"))
    entries = discover(tmp_path, TARGET)
    assert not any("mixed tags" in e.reason for e in entries)
    assert next(e for e in entries if e.selector == "tool.uv.sources.any-agent.tag").status == "ready"


def test_mixed_tags_are_scoped_to_the_nearest_lock_owner(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("any-agent"))
    (tmp_path / "uv.lock").write_text("")
    backend = tmp_path / "backend"
    backend.mkdir()
    (backend / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("verbs", "blueprint-v0.31.0"))
    (backend / "uv.lock").write_text("")
    assert all(e.status == "ready" for e in discover(tmp_path, TARGET))
    (backend / "uv.lock").unlink()
    assert all(e.status == "blocked" and "mixed tags" in e.reason for e in discover(tmp_path, TARGET))


def test_rename_preserves_requirement_suffix_and_does_not_promise_missing_edits(tmp_path: Path, offline) -> None:
    requirement = "Any_Gate[pytest]>=1; python_version >= '3.12'"
    (tmp_path / "pyproject.toml").write_text(f'[project]\ndependencies = ["{requirement}"]\n[tool.uv.sources]\n' + source("Any_Gate"))
    entries = discover(tmp_path, TARGET)
    entry = next(e for e in entries if e.selector == "project.dependencies[0]")
    assert entry.before == requirement
    assert entry.after == "gate-runner[pytest]>=1; python_version >= '3.12'"
    assert not any("subdirectory" in e.reason and "proposal" in e.reason for e in entries)


def test_rename_collision_is_local_to_the_manifest_project(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["any-gate"]')
    backend = tmp_path / "backend"
    backend.mkdir()
    (backend / "pyproject.toml").write_text('[project]\ndependencies = ["gate-runner"]')
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "ready"
    assert entry.after == "gate-runner"


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("group", '"dev"', "conditional"),
        ("subdirectory", '"packages/unrelated"', "subdirectory"),
        ("tag", '"any-agent-v0.24"', "package-specific tag"),
    ],
)
def test_unclassifiable_source_fields_block(tmp_path: Path, offline, field: str, value: str, reason: str) -> None:
    text = source("any-agent")
    data = tomllib.loads("[tool.uv.sources]\n" + text)["tool"]["uv"]["sources"]["any-agent"]
    data[field] = tomllib.loads(f"value = {value}")["value"]
    source_text = ", ".join(f'{key} = "{item}"' for key, item in data.items())
    (tmp_path / "pyproject.toml").write_text(f"[tool.uv.sources]\nany-agent = {{ {source_text} }}")
    assert any(e.status == "blocked" and reason in e.reason for e in discover(tmp_path, TARGET))


@pytest.mark.parametrize("spec", ['path = "../shelf/packages/any-agent"', 'url = "https://example.org/any_agent.whl"'])
@pytest.mark.parametrize("name", ["any-agent", "verbs"])
def test_unclassifiable_non_git_source_for_a_shelf_package_blocks(tmp_path: Path, offline, spec: str, name: str) -> None:
    (tmp_path / "pyproject.toml").write_text(f"[tool.uv.sources]\n{name} = {{ {spec} }}")
    assert any(e.status == "blocked" for e in discover(tmp_path, TARGET))


def test_fork_held_removed_package_blocks_with_its_own_decision(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text(
        "[tool.uv.sources]\n" + source("argparse-mcp", "held").replace(URL, "https://github.com/fork/shelf")
    )
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"
    assert "removed at 0.32.0 (use verbs)" in entry.reason
    assert entry.decision_id != "./shelf-snapshot"


def test_removal_decisions_are_distinct_from_snapshot_and_each_other(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["argparse-mcp", "mcp-feedback"]\n[tool.uv.sources]\n' + source("any-agent")
    )
    entries = discover(tmp_path, TARGET)
    assert len({e.decision_id for e in entries}) == 3


def test_directory_symlink_named_as_manifest_has_no_raw_shelf_signal(tmp_path: Path, offline) -> None:
    target = tmp_path / ".hidden"
    target.mkdir()
    (tmp_path / "pyproject.toml").symlink_to(target, target_is_directory=True)
    # A directory is not a readable manifest and contains no evidence of shelf use.
    assert discover(tmp_path, TARGET) == ()


def _apply_ready_entries(path: Path, entries) -> None:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    for entry in entries:
        assert entry.status == "ready"
        if entry.selector == "project.dependencies[0]":
            assert data["project"]["dependencies"][0] == entry.before
            data["project"]["dependencies"][0] = entry.after
            continue
        key = entry.selector.removeprefix("tool.uv.sources.")
        sources = data["tool"]["uv"]["sources"]
        if key in sources:
            assert key == entry.before
            sources[entry.after] = sources.pop(key)
        else:
            name, field = key.rsplit(".", 1)
            assert sources[name][field] == entry.before
            sources[name][field] = entry.after
    dependencies = ", ".join(json.dumps(r) for r in data["project"]["dependencies"])
    text = f"[project]\ndependencies = [{dependencies}]\n[tool.uv.sources]\n"
    for name, value in data["tool"]["uv"]["sources"].items():
        fields = ", ".join(f'{field} = "{item}"' for field, item in value.items())
        text += f'"{name}" = {{ {fields} }}\n'
    path.write_text(text, encoding="utf-8")


def test_complete_rename_is_one_decision_and_converges_after_applying_only_ready_entries(tmp_path: Path, offline) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_text('[project]\ndependencies = ["any-gate[pytest]>=1"]\n[tool.uv.sources]\n' + source("any-gate"))
    entries = discover(tmp_path, TARGET)
    assert len({e.decision_id for e in entries}) == 1
    assert {e.selector for e in entries} == {
        "project.dependencies[0]",
        "tool.uv.sources.any-gate",
        "tool.uv.sources.any-gate.tag",
        "tool.uv.sources.any-gate.subdirectory",
    }
    _apply_ready_entries(path, entries)
    assert tomllib.loads(path.read_text())["project"]["dependencies"] == ["gate-runner[pytest]>=1"]
    assert discover(tmp_path, TARGET) == ()


@pytest.mark.parametrize("name", ["any-agent", "odd-name"])
@pytest.mark.parametrize(
    "url",
    [
        "git+https://github.com/fork/shelf@x",
        "file:///tmp/shelf/packages/any-agent",
        "https://github.com/yoselabs/shelf/archive/main.zip",
        "https://example.org/YoSeLaBs/artifact.zip",
    ],
)
def test_direct_shelf_signals_are_never_silent(tmp_path: Path, offline, name: str, url: str) -> None:
    requirement = f"{name} @ {url}"
    (tmp_path / "pyproject.toml").write_text(f'[project]\ndependencies = ["{requirement}"]')
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"
    assert entry.before == requirement


def test_direct_reference_for_known_shelf_name_blocks_even_without_url_signal(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["verbs @ https://example.org/package.whl"]')
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"


@pytest.mark.parametrize(
    "url",
    [
        "github:yoselabs/shelf",
        "git@GitHub.com:yoselabs/shelf.git",
        "git@github.com:/yoselabs/shelf",
        URL + "@tag",
        URL + "/tree/main",
        URL + ".git@tag#fragment",
    ],
)
def test_unusual_git_spellings_are_name_agnostic_blockers(tmp_path: Path, offline, url: str) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("odd-name").replace(URL, url))
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"
    assert entry.before == url
    assert entry.after == URL
    assert "spelling" in entry.reason


def test_fork_source_with_unrelated_name_is_a_fork_blocker(tmp_path: Path, offline) -> None:
    url = "https://github.com/fork/shelf.git"
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("odd-name").replace(URL, url))
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"
    assert "fork" in entry.reason


@pytest.mark.parametrize(
    "sources",
    [
        'torch = [{ index = "pytorch", marker = "sys_platform == \'linux\'" }]',
        "local-lib = { workspace = true }",
    ],
)
def test_unrelated_conditional_or_workspace_sources_are_ignored(tmp_path: Path, offline, sources: str) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + sources)
    assert discover(tmp_path, TARGET) == ()


@pytest.mark.parametrize("name", ["odd-name", "any-agent"])
def test_conditional_source_with_shelf_signal_still_blocks(tmp_path: Path, offline, name: str) -> None:
    (tmp_path / "pyproject.toml").write_text(f'[tool.uv.sources]\n{name} = [{{git = "{URL}", tag = "old"}}]')
    assert any(e.status == "blocked" for e in discover(tmp_path, TARGET))


def test_partly_migrated_sources_at_target_do_not_get_mixed_tag_blockers(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("any-agent", TARGET) + source("verbs"))
    entries = discover(tmp_path, TARGET)
    assert len(entries) == 1
    assert entries[0].selector == "tool.uv.sources.verbs.tag"
    assert entries[0].status == "blocked"
    assert "mixed tags" in entries[0].reason


def test_rename_with_override_is_one_blocked_decision_instead_of_creating_a_later_blocker(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.uv]\noverride-dependencies = ["any-gate>=1"]\n[tool.uv.sources]\n' + source("any-gate"))
    entries = discover(tmp_path, TARGET)
    assert len({e.decision_id for e in entries}) == 1
    assert all(e.status == "blocked" for e in entries)
    assert any("override-dependencies" in e.reason for e in entries)


@pytest.mark.parametrize("name", ["any-llm", "verbs", "any-gate"])
def test_workspace_members_bypass_shelf_policy_even_for_shelf_names(tmp_path: Path, offline, name: str) -> None:
    (tmp_path / "pyproject.toml").write_text(f'[project]\ndependencies = ["{name}"]\n[tool.uv.sources]\n{name} = {{ workspace = true }}')
    assert discover(tmp_path, TARGET) == ()


def test_rename_and_ordinary_snapshot_sources_share_one_convergent_decision(tmp_path: Path, offline) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_text('[project]\ndependencies = ["any-gate"]\n[tool.uv.sources]\n' + source("any-gate") + source("verbs"))
    entries = discover(tmp_path, TARGET)
    snapshot = [entry for entry in entries if entry.decision_id == "./shelf-snapshot"]
    assert snapshot == list(entries)
    _apply_ready_entries(path, snapshot)
    assert discover(tmp_path, TARGET) == ()


def test_tag_only_snapshot_application_leaves_explicit_incomplete_rename_blocker(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["any-gate"]\n[tool.uv.sources]\n' + source("any-gate", TARGET) + source("verbs", TARGET)
    )
    entries = discover(tmp_path, TARGET)
    assert any(e.status == "blocked" and "incomplete" in e.reason and "rename" in e.reason for e in entries)
    assert not any(e.status == "ready" for e in entries)


def test_snapshot_decision_is_shared_by_lock_owner_and_separate_for_independent_locks(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("verbs"))
    (tmp_path / "uv.lock").write_text("")
    backend = tmp_path / "backend"
    backend.mkdir()
    (backend / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("any-gate"))
    assert {entry.decision_id for entry in discover(tmp_path, TARGET)} == {"./shelf-snapshot"}
    (backend / "uv.lock").write_text("")
    assert {entry.decision_id for entry in discover(tmp_path, TARGET)} == {"./shelf-snapshot", "backend/shelf-snapshot"}


def test_bookshelf_direct_reference_is_not_a_shelf_signal(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["unrelated @ https://github.com/example/bookshelf/archive/main.zip"]'
    )
    assert discover(tmp_path, TARGET) == ()


@pytest.mark.parametrize(
    "table,key,requirements",
    [
        ("tool.uv", "build-constraint-dependencies", '["argparse-mcp"]'),
        ("tool.uv.extra-build-dependencies", "some-build", '["argparse-mcp"]'),
        ("tool.uv.extra-build-dependencies", "some-build", '[{ requirement = "argparse-mcp", match-runtime = true }]'),
    ],
)
def test_build_requirement_tables_report_removed_packages(tmp_path: Path, offline, table: str, key: str, requirements: str) -> None:
    (tmp_path / "pyproject.toml").write_text(f"[{table}]\n{key} = {requirements}")
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"
    assert "argparse-mcp was removed" in entry.reason


@pytest.mark.parametrize(
    "field,value",
    [
        ("git", '"https://github.com/fork/shelf"'),
        ("url", '"https://example.org/package.whl"'),
        ("path", '"../local"'),
        ("tag", '"held"'),
        ("rev", '"sha"'),
        ("branch", '"main"'),
        ("subdirectory", '"packages/verbs"'),
        ("index", '"pypi"'),
    ],
)
def test_workspace_with_another_source_selector_is_ambiguous_and_preserves_verbatim_input(
    tmp_path: Path, offline, field: str, value: str
) -> None:
    text = f"[tool.uv.sources]\nverbs = {{ workspace = true, {field} = {value} }} # keep original text\n"
    (tmp_path / "pyproject.toml").write_text(text)
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"
    assert "ambiguous source" in entry.reason
    assert entry.before == f"{{ workspace = true, {field} = {value} }}"


@pytest.mark.parametrize("name", ["any-gate", "argparse-mcp"])
@pytest.mark.parametrize("lock", [False, True])
def test_workspace_names_are_inherited_by_members_of_the_same_owner(tmp_path: Path, offline, name: str, lock: bool) -> None:
    (tmp_path / "pyproject.toml").write_text(
        f'[tool.uv.workspace]\nmembers = ["packages/*"]\n[tool.uv.sources]\n{name} = {{workspace = true}}'
    )
    if lock:
        (tmp_path / "uv.lock").write_text("")
    member = tmp_path / "packages/member"
    member.mkdir(parents=True)
    (member / "pyproject.toml").write_text(f'[project]\ndependencies = ["{name}"]')
    assert discover(tmp_path, TARGET) == ()


def test_nested_workspace_root_scopes_local_names_without_a_lock(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["any-gate"]')
    workspace = tmp_path / "backend"
    member = workspace / "packages/member"
    member.mkdir(parents=True)
    (workspace / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/*"]\n[tool.uv.sources]\nany-gate = {workspace = true}'
    )
    (member / "pyproject.toml").write_text('[project]\ndependencies = ["any-gate"]')
    entries = discover(tmp_path, TARGET)
    assert len(entries) == 1
    assert entries[0].project == "."


def test_blocked_decision_has_no_ready_entries_and_names_its_blocker(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text(
        "[tool.uv.sources]\n" + source("any-agent") + source("verbs").replace("tag =", 'rev = "sha", tag =')
    )
    entries = discover(tmp_path, TARGET)
    assert len(entries) == 2
    assert len({entry.decision_id for entry in entries}) == 1
    assert all(entry.status == "blocked" for entry in entries)
    blocker = next(entry for entry in entries if entry.selector == "tool.uv.sources.verbs.tag")
    dependent = next(entry for entry in entries if entry.selector == "tool.uv.sources.any-agent.tag")
    assert blocker.id in dependent.reason


def test_renamed_fork_at_target_has_unique_entry_ids_without_incomplete_snapshot_diagnosis(tmp_path: Path, offline) -> None:
    (tmp_path / "pyproject.toml").write_text(
        "[tool.uv.sources]\n" + source("any-gate", TARGET).replace(URL, "https://github.com/fork/shelf")
    )
    entries = discover(tmp_path, TARGET)
    assert all(entry.status == "blocked" for entry in entries)
    assert any("fork" in entry.reason for entry in entries)
    assert not any("incomplete snapshot" in entry.reason for entry in entries)


def test_project_path_containing_removal_word_does_not_change_decision_scope(tmp_path: Path, offline) -> None:
    (tmp_path / "uv.lock").write_text("")
    folder = tmp_path / "apps/shelf-removal/backend"
    folder.mkdir(parents=True)
    (folder / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("verbs"))
    (entry,) = discover(tmp_path, TARGET)
    assert entry.decision_id == "./shelf-snapshot"


def test_manifest_enumeration_error_uses_the_lock_owners_decision(tmp_path: Path, offline, monkeypatch) -> None:
    (tmp_path / "uv.lock").write_text("")
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\n" + source("verbs"))
    unavailable = tmp_path / "unreadable"
    unavailable.mkdir()
    original = os.scandir

    def scandir(path):
        if path == unavailable:
            raise PermissionError(13, "simulated unreadable directory", str(path))
        return original(path)

    monkeypatch.setattr(os, "scandir", scandir)
    entries = discover(tmp_path, TARGET)
    assert {entry.decision_id for entry in entries} == {"./shelf-snapshot"}
    assert all(entry.status == "blocked" for entry in entries)


@pytest.mark.parametrize("folder", ["packages/member", "independent"])
def test_own_git_source_overrides_inherited_workspace_name_and_rename_converges(tmp_path: Path, offline, folder: str) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/*", "independent"]\n[tool.uv.sources]\nany-gate = {workspace = true}'
    )
    (tmp_path / "uv.lock").write_text("")
    member = tmp_path / folder
    member.mkdir(parents=True)
    path = member / "pyproject.toml"
    path.write_text('[project]\ndependencies = ["any-gate[pytest]>=1"]\n[tool.uv.sources]\n' + source("any-gate"))
    entries = discover(tmp_path, TARGET)
    assert len(entries) == 4
    assert {entry.decision_id for entry in entries} == {"./shelf-snapshot"}
    dependency = next(entry for entry in entries if entry.selector == "project.dependencies[0]")
    assert dependency.after == "gate-runner[pytest]>=1"
    _apply_ready_entries(path, entries)
    assert tomllib.loads(path.read_text())["project"]["dependencies"] == ["gate-runner[pytest]>=1"]
    assert discover(tmp_path, TARGET) == ()


@pytest.mark.parametrize("name", ["verbs", "unrelated"])
@pytest.mark.parametrize("field", ["editable", "package", "dev-dependency"])
def test_workspace_modifiers_only_block_shelf_names_under_their_own_decision(tmp_path: Path, offline, name: str, field: str) -> None:
    value = f"{{ workspace = true, {field} = false }}"
    (tmp_path / "pyproject.toml").write_text(f"[tool.uv.sources]\n{name} = {value}\n" + source("any-agent"))
    entries = discover(tmp_path, TARGET)
    snapshot = next(entry for entry in entries if entry.selector == "tool.uv.sources.any-agent.tag")
    assert snapshot.status == "ready"
    others = [entry for entry in entries if entry is not snapshot]
    if name == "unrelated":
        assert others == []
    else:
        (blocker,) = others
        assert blocker.status == "blocked"
        assert blocker.before == value
        assert blocker.decision_id != snapshot.decision_id


@pytest.mark.parametrize("name", ["any-gate", "verbs", "argparse-mcp", "unrelated"])
@pytest.mark.parametrize("folder", [".", "packages/member"])
def test_modified_workspace_source_still_binds_local_requirements(tmp_path: Path, offline, name: str, folder: str) -> None:
    value = "{ workspace = true, editable = false }"
    root_text = f'[tool.uv.workspace]\nmembers = ["packages/*"]\n[tool.uv.sources]\n{name} = {value}\n'
    dependency = f'[project]\ndependencies = ["{name}"]\n'
    if folder == ".":
        root_text = dependency + root_text
    else:
        member = tmp_path / folder
        member.mkdir(parents=True)
        (member / "pyproject.toml").write_text(dependency)
    (tmp_path / "pyproject.toml").write_text(root_text)
    (tmp_path / "uv.lock").write_text("")
    entries = discover(tmp_path, TARGET)
    assert not any(entry.status == "ready" for entry in entries)
    if name == "unrelated":
        assert entries == ()
    else:
        (blocker,) = entries
        assert blocker.status == "blocked"
        assert blocker.selector == f"tool.uv.sources.{name}"
        assert blocker.decision_id == f"/shelf-workspace-source/./{name}"
        assert blocker.before == value
        assert "ambiguous source" in blocker.reason
