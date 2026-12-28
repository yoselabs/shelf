from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.impact import assess_impact
from blueprint.release_inventory import Inventory, ReleasePolicy, build_inventory

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def lock(tmp_path: Path) -> str:
    path = tmp_path / "uv.lock"
    path.write_text(
        """version = 1
[[package]]
name = "parent"
version = "1"
source = {git = "https://github.com/yoselabs/shelf?subdirectory=packages/parent#old"}
dependencies = [{name="child"}]
[package.optional-dependencies]
extra = [{name="optional"}]
[package.dev-dependencies]
dev = [{name="dev-only"}]
[[package]]
name = "child"
version = "1"
source = {git = "https://github.com/yoselabs/shelf#old"}
[[package]]
name = "optional"
version = "1"
source = {git = "https://github.com/yoselabs/shelf#old"}
[[package]]
name = "dev-only"
version = "1"
source = {git = "https://github.com/yoselabs/shelf#old"}
""",
        encoding="utf-8",
    )
    return path.read_text(encoding="utf-8")


def test_direct_transitive_optional_and_dev_impacts_are_separate(lock: str) -> None:
    manifests = {
        f"packages/{name}/pyproject.toml": f'[project]\nname="{name}"\nversion="2"\n'
        for name in ("parent", "child", "optional", "dev-only")
    }
    target = build_inventory(manifests, {})
    result = assess_impact(
        lock,
        ["parent"],
        target,
        optional={"extra": ["optional"]},
        groups={"dev": ["dev-only"]},
        locked_tools={"ruff": "1", "uv": "2"},
        reviewed_tools={"ruff": "2"},
    )
    assert {(row.package, row.scope, row.direct) for row in result.changes if row.kind == "runtime"} == {
        ("parent", "runtime", True),
        ("child", "runtime", False),
        ("optional", "optional:extra", True),
        ("dev-only", "dev:dev", True),
    }
    assert not result.certain
    assert any("uv" in reason and "unresolved" in reason for reason in result.reasons)
    entries = result.to_entries("backend")
    assert {entry.kind for entry in entries} == {"runtime", "tool"}
    assert all(entry.decision_id for entry in entries)
    assert any(entry.status == "blocked" for entry in entries)
    assert any(entry.kind == "tool" and entry.status == "ready" for entry in entries)
    assert result == assess_impact(
        lock,
        ["parent"],
        target,
        optional={"extra": ["optional"]},
        groups={"dev": ["dev-only"]},
        locked_tools={"uv": "2", "ruff": "1"},
        reviewed_tools={"ruff": "2"},
    )


def test_registry_bridge_and_new_target_edges_do_not_hide_missing_metadata() -> None:
    lock = """[[package]]
name="bridge"
version="1"
source={registry="https://pypi.org/simple"}
dependencies=[{name="child"}]
[[package]]
name="child"
version="1"
source={git="https://github.com/yoselabs/shelf#old"}
"""
    target = build_inventory(
        {
            "packages/child/pyproject.toml": """[project]
name="child"
version="2"
dependencies=["new-shelf-package"]
"""
        },
        {},
    )
    result = assess_impact(lock, ["bridge"], target)
    assert not result.certain
    assert any(row.package == "child" and not row.direct and row.reason == "version changed" for row in result.changes)
    assert any("new-shelf-package" in reason and "missing lock entry" in reason for reason in result.reasons)
    assert not any(row.package == "bridge" for row in result.changes)


@pytest.mark.parametrize("old_digest, expected", [(None, "revision unknown"), ("different", "content changed"), ("same", None)])
def test_equal_versions_compare_content(lock: str, old_digest: str | None, expected: str | None) -> None:
    target = build_inventory({"packages/child/pyproject.toml": '[project]\nname="child"\nversion="1"'}, {})
    result = assess_impact(lock, ["child"], target, locked_digests={"child": old_digest} if old_digest else {})
    assert result.changes[0].reason == "revision unknown"
    with_digest = build_inventory(
        {"packages/child/pyproject.toml": '[project]\nname="child"\nversion="1"'}, {"child": {"src/child.py": b"same"}}
    )
    digest = with_digest.packages[0].content_digest
    held = {"child": digest} if old_digest == "same" and digest else {"child": old_digest} if old_digest else {}
    result = assess_impact(lock, ["child"], with_digest, locked_digests=held)
    assert ([row.reason for row in result.changes] or [None]) == [expected]


@pytest.mark.parametrize(
    "text, requirements, reason",
    [
        ("invalid = [", ["parent"], "unparsable lock"),
        ("version=1", ["parent"], "missing lock entry"),
        ('[[package]]\nname="parent"\nversion="1"\nsource={git="https://github.com/yoselabs/shelf"}', ["parent"], "absent from target"),
    ],
)
def test_incomplete_metadata_blocks_certainty(text: str, requirements: list[str], reason: str) -> None:
    result = assess_impact(text, requirements, build_inventory({}, {}))
    assert not result.certain
    assert any(reason in item for item in result.reasons)
    assert any(entry.status == "blocked" for entry in result.to_entries("."))


@pytest.mark.parametrize("child", ["colorama", "shelf-child"])
@pytest.mark.parametrize(
    "condition",
    ["marker=\"sys_platform == 'win32'\"", 'marker="sys_platform == \'win32\'", extra=["x"]'],
)
def test_conditional_edges_block_only_when_their_closure_reaches_shelf(child: str, condition: str) -> None:
    bridge_dependencies = "[]" if "extra=" in condition else f'[{{name="{child}"}}]'
    lock = f'''[[package]]
name="app"
version="1"
source={{virtual="."}}
dependencies=[{{name="bridge", {condition}}}, {{name="colorama", marker="sys_platform == 'win32'"}}, {{name="plain"}}]
[[package]]
name="bridge"
version="1"
source={{registry="https://pypi.org/simple"}}
dependencies={bridge_dependencies}
[package.optional-dependencies]
x=[{{name="{child}"}}]
[[package]]
name="colorama"
version="1"
source={{registry="https://pypi.org/simple"}}
[[package]]
name="plain"
version="1"
source={{git="https://github.com/yoselabs/shelf#old"}}
[[package]]
name="shelf-child"
version="1"
source={{git="https://github.com/yoselabs/shelf#old"}}
'''
    manifests = {f"packages/{name}/pyproject.toml": f'[project]\nname="{name}"\nversion="2"' for name in ("plain", "shelf-child")}
    result = assess_impact(lock, ["app"], build_inventory(manifests, {}))
    assert result.certain == (child == "colorama")
    if child == "colorama":
        assert {row.package for row in result.changes} == {"plain"}
    else:
        assert any("bridge" in reason and "conditional" in reason for reason in result.reasons)


def test_dependency_dev_and_unselected_optional_groups_are_not_installed(lock: str) -> None:
    target = build_inventory(
        {
            "packages/parent/pyproject.toml": """[project]
name="parent"
version="2"
[project.optional-dependencies]
extra=["missing-optional"]
[dependency-groups]
dev=["missing-dev"]
""",
            "packages/child/pyproject.toml": '[project]\nname="child"\nversion="2"',
        },
        {},
    )
    text = lock.replace('dev = [{name="dev-only"}]', 'dev = [{name="absent-lock-dev"}]')
    result = assess_impact(text, ["parent"], target)
    assert result.certain
    assert {row.package for row in result.changes} == {"parent", "child"}


def test_selected_lock_extra_stays_in_the_runtime_scope(lock: str) -> None:
    text = '[[package]]\nname="bridge"\nversion="1"\n'
    text += 'source={registry="https://pypi.org/simple"}\ndependencies=[{name="parent", extra=["extra"]}]\n'
    manifests = {f"packages/{name}/pyproject.toml": f'[project]\nname="{name}"\nversion="2"' for name in ("parent", "child", "optional")}
    result = assess_impact(text + lock.removeprefix("version = 1\n"), ["bridge"], build_inventory(manifests, {}))
    assert result.certain
    assert any(row.package == "optional" and row.scope == "runtime" for row in result.changes)
    assert all(not row.scope.startswith("optional:") for row in result.changes)


@pytest.mark.parametrize(
    ("policy", "source"),
    [
        ("", '{path="../old"}'),
        ("", '{editable="../old"}'),
        ("", '{virtual="../old"}'),
        ("", "{}"),
        ("", '{unknown="old"}'),
        ('[removed]\nold={at="2", use="new"}', '{path="../old"}'),
        ('[renamed]\nold="new"', '{path="../old"}'),
    ],
)
def test_known_shelf_names_with_unsupported_sources_block(source: str, policy: str) -> None:
    name = "new" if policy else "old"
    target = build_inventory({f"packages/{name}/pyproject.toml": f'[project]\nname="{name}"\nversion="2"'}, {}, removal_map=policy)
    text = f'[[package]]\nname="old"\nversion="1"\nsource={source}'
    result = assess_impact(text, ["old"], target)
    assert not result.certain
    assert any("old" in reason and "shelf package locked through an unsupported source" in reason for reason in result.reasons)


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/YoseLabs/Shelf.git/",
        "https://www.github.com/YoseLabs/Shelf.git",
        "git@github.com:YoseLabs/Shelf.git",
        "ssh://git@github.com/YoseLabs/Shelf.git",
    ],
)
def test_removed_package_is_recognized_from_normalized_git_source(url: str) -> None:
    text = f'[[package]]\nname="old"\nversion="1"\nsource={{git="{url}#old"}}'
    result = assess_impact(text, ["old"], build_inventory({}, {}))
    assert not result.certain
    assert any("old" in reason and "absent from target" in reason for reason in result.reasons)


@pytest.mark.parametrize("locked_name, reviewed_name", [("Ruff", "ruff"), ("ruff", "Ruff")])
def test_normalized_digest_and_tool_names_compare_equal(lock: str, locked_name: str, reviewed_name: str) -> None:
    target = build_inventory(
        {"packages/child/pyproject.toml": '[project]\nname="child"\nversion="1"'}, {"child": {"src/child.py": b"same"}}
    )
    digest = target.packages[0].content_digest
    assert digest is not None
    result = assess_impact(
        lock,
        ["child"],
        target,
        locked_digests={"Child": digest},
        locked_tools={locked_name: "1"},
        reviewed_tools={reviewed_name: "1"},
    )
    assert result.certain
    assert result.changes == ()


def test_resolution_forks_block_only_the_ambiguous_package(lock: str) -> None:
    fork = '[[package]]\nname="child"\nversion="9"\nsource={git="https://github.com/yoselabs/shelf#other"}\n'
    target = build_inventory({"packages/child/pyproject.toml": '[project]\nname="child"\nversion="2"'}, {})
    result = assess_impact(lock + fork, ["child"], target, locked_tools={"ruff": "1"}, reviewed_tools={"ruff": "2"})
    assert not result.certain
    assert any("child" in reason and "multiple locked versions" in reason for reason in result.reasons)
    assert not any("unparsable lock" in reason for reason in result.reasons)
    assert any(row.kind == "tool" and not row.blocked for row in result.changes)
    unrelated_target = build_inventory({"packages/optional/pyproject.toml": '[project]\nname="optional"\nversion="2"'}, {})
    unrelated = assess_impact(lock + fork, ["optional"], unrelated_target)
    assert unrelated.certain


def test_recorded_rename_is_an_informational_consequence() -> None:
    target = build_inventory({"packages/new/pyproject.toml": '[project]\nname="new"\nversion="2"'}, {}, removal_map='[renamed]\nold="new"')
    lock = '[[package]]\nname="old"\nversion="1"\nsource={git="https://github.com/yoselabs/shelf#old"}'
    result = assess_impact(lock, ["old"], target)
    assert result.certain
    row = result.changes[0]
    assert row.package == "old"
    assert "old" in row.reason
    assert "new" in row.reason
    assert "renamed" in row.reason
    assert result.to_entries(".")[0].status == "informational"


@pytest.mark.parametrize("requirements", [["app"], ["any-llm[openai]"]])
def test_selected_any_llm_openai_extra_is_certain(requirements: list[str]) -> None:
    lock = """[[package]]
name="app"
version="1"
source={virtual="."}
dependencies=[{ name = "any-llm", extra = ["openai"] }]
[[package]]
name="any-llm"
version="1"
source={git="https://github.com/yoselabs/shelf#old"}
[package.optional-dependencies]
openai=[{name="openai"}]
[[package]]
name="openai"
version="1"
source={registry="https://pypi.org/simple"}
"""
    target = build_inventory(
        {
            "packages/any-llm/pyproject.toml": """[project]
name="any-llm"
version="2"
[project.optional-dependencies]
openai=["openai>=1"]
""",
        },
        {},
    )
    result = assess_impact(lock, requirements, target)
    assert result.certain
    assert {(row.package, row.scope) for row in result.changes} == {("any-llm", "runtime")}


def test_target_dependency_extra_is_selected_without_blocking() -> None:
    lock = """[[package]]
name="parent"
version="1"
source={git="https://github.com/yoselabs/shelf#old"}
dependencies=[{name="async-scope", extra=["asgi"]}]
[[package]]
name="async-scope"
version="1"
source={git="https://github.com/yoselabs/shelf#old"}
[package.optional-dependencies]
asgi=[{name="asgi-helper"}]
[[package]]
name="asgi-helper"
version="1"
source={registry="https://pypi.org/simple"}
"""
    target = build_inventory(
        {
            "packages/parent/pyproject.toml": '[project]\nname="parent"\nversion="2"\ndependencies=["async-scope[asgi]"]',
            "packages/async-scope/pyproject.toml": '[project]\nname="async-scope"\nversion="2"',
        },
        {},
    )
    result = assess_impact(lock, ["parent"], target)
    assert result.certain
    assert {(row.package, row.scope) for row in result.changes} == {("parent", "runtime"), ("async-scope", "runtime")}


@pytest.mark.parametrize(
    "requirements, text",
    [
        (["missing; sys_platform == 'win32'"], "version=1"),
        (
            ["bridge"],
            """[[package]]
name="bridge"
version="1"
source={registry="https://pypi.org/simple"}
dependencies=[{name="missing", marker="sys_platform == 'win32'"}]
""",
        ),
        (
            ["bridge; sys_platform == 'win32'"],
            """[[package]]
name="bridge"
version="1"
source={registry="https://pypi.org/simple"}
dependencies=[{name="missing"}]
""",
        ),
    ],
)
def test_conditional_unknown_closures_block(requirements: list[str], text: str) -> None:
    result = assess_impact(text, requirements, build_inventory({}, {}))
    assert not result.certain
    assert any("missing" in reason and "conditional edge to a package missing from the lock" in reason for reason in result.reasons)


def test_conditional_target_dependency_missing_from_lock_blocks(lock: str) -> None:
    target = build_inventory(
        {
            "packages/child/pyproject.toml": """[project]
name="child"
version="2"
dependencies=["missing; sys_platform == 'win32'"]
""",
        },
        {},
    )
    result = assess_impact(lock, ["child"], target)
    assert not result.certain
    assert any("missing" in reason and "conditional edge to a package missing from the lock" in reason for reason in result.reasons)


@pytest.mark.parametrize("descendant", ["colorama", "child"])
def test_non_shelf_resolution_forks_block_only_when_they_reach_shelf(lock: str, descendant: str) -> None:
    forks = "".join(
        f'''[[package]]
name="bridge"
version="{version}"
source={{registry="https://pypi.org/simple"}}
resolution-markers=["python_version == '{version}'"]
dependencies=[{{name="{descendant}"}}]
'''
        for version in ("1", "2")
    )
    external = '[[package]]\nname="colorama"\nversion="1"\nsource={registry="https://pypi.org/simple"}\n'
    manifests = {f"packages/{name}/pyproject.toml": f'[project]\nname="{name}"\nversion="2"' for name in ("child", "optional")}
    result = assess_impact(lock + forks + external, ["bridge", "optional"], build_inventory(manifests, {}))
    assert result.certain == (descendant == "colorama")
    assert any(row.package == "optional" and not row.blocked for row in result.changes)
    if descendant == "child":
        assert any("bridge" in reason and "multiple locked versions" in reason for reason in result.reasons)


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/yoselabs/shelf-x.git",
        "git@github.com:yoselabs/shelf-x.git",
        "https://example.com/yoselabs/shelf",
    ],
)
def test_other_repository_identities_are_not_shelf(url: str) -> None:
    text = f'[[package]]\nname="external"\nversion="1"\nsource={{git="{url}"}}'
    result = assess_impact(text, ["external"], build_inventory({}, {}))
    assert result.certain
    assert result.changes == ()


@pytest.mark.parametrize(
    ("group_state", "entry_point", "source"),
    [
        ("absent", "root", '{git="https://github.com/yoselabs/shelf#old"}'),
        ("absent", "root", '{registry="https://pypi.org/simple"}'),
        ("absent", "edge", '{git="https://github.com/yoselabs/shelf#old"}'),
        ("absent", "edge", '{registry="https://pypi.org/simple"}'),
        ("absent", "conditional", '{git="https://github.com/yoselabs/shelf#old"}'),
        ("absent", "conditional", '{registry="https://pypi.org/simple"}'),
        ("present", "root", '{git="https://github.com/yoselabs/shelf#old"}'),
        ("present", "root", '{registry="https://pypi.org/simple"}'),
        ("present", "edge", '{git="https://github.com/yoselabs/shelf#old"}'),
        ("present", "edge", '{registry="https://pypi.org/simple"}'),
        ("present", "conditional", '{git="https://github.com/yoselabs/shelf#old"}'),
        ("present", "conditional", '{registry="https://pypi.org/simple"}'),
        ("missing-dependency", "root", '{git="https://github.com/yoselabs/shelf#old"}'),
        ("missing-dependency", "root", '{registry="https://pypi.org/simple"}'),
    ],
)
def test_selected_extra_requires_held_group_metadata(source: str, entry_point: str, group_state: str) -> None:
    text = f'[[package]]\nname="bridge"\nversion="1"\nsource={source}\n'
    if group_state != "absent":
        text += '[package.optional-dependencies]\nx=[{name="child"}]\n'
    if group_state != "missing-dependency":
        text += '[[package]]\nname="child"\nversion="1"\nsource={git="https://github.com/yoselabs/shelf#old"}\n'
    requirements = ["bridge[x]"]
    if entry_point == "edge":
        text += '[[package]]\nname="app"\nversion="1"\nsource={virtual="."}\ndependencies=[{name="bridge", extra=["x"]}]\n'
        requirements = ["app"]
    elif entry_point == "conditional":
        requirements = ["bridge[x]; sys_platform == 'win32'"]
    names = ("bridge", "child") if "git=" in source else ("child",)
    manifests = {f"packages/{name}/pyproject.toml": f'[project]\nname="{name}"\nversion="2"' for name in names}
    result = assess_impact(text, requirements, build_inventory(manifests, {}))
    if group_state == "absent":
        harmless = "git=" not in source and entry_point == "edge"
        assert result.certain == harmless
        notes = [row for row in result.changes if "selected extra absent from lock" in row.reason]
        assert len(notes) == 1
        assert notes[0].blocked != harmless
        assert "bridge" in notes[0].reason
        assert "x" in notes[0].reason
    elif group_state == "missing-dependency":
        assert not result.certain
        assert any("child" in reason and "missing lock entry" in reason for reason in result.reasons)
    elif entry_point != "conditional":
        assert result.certain
        assert any(row.package == "child" and row.scope == "runtime" for row in result.changes)
    else:
        assert not result.certain
        assert any("conditional marker" in reason for reason in result.reasons)


@pytest.mark.parametrize("change", ["version", "content"])
def test_live_old_name_keeps_its_release_changes_visible(lock: str, change: str) -> None:
    version = "2" if change == "version" else "1"
    manifests = {
        "packages/parent/pyproject.toml": f'[project]\nname="parent"\nversion="{version}"',
        "packages/child/pyproject.toml": '[project]\nname="child"\nversion="2"',
        "packages/new/pyproject.toml": '[project]\nname="new"\nversion="9"',
    }
    target = build_inventory(manifests, {"parent": {"src/parent.py": b"changed"}}, removal_map='[renamed]\nparent="new"')
    result = assess_impact(lock, ["parent"], target, locked_digests={"parent": "different"})
    assert not result.certain
    assert any("parent" in reason and "old name still live" in reason for reason in result.reasons)
    assert any(row.package == "parent" and row.reason == f"{change} changed" for row in result.changes)
    assert not any(row.package == "parent" and "renamed to" in row.reason for row in result.changes)


@pytest.mark.parametrize("mapping", ["locked_digests", "locked_tools", "reviewed_tools"])
def test_normalized_key_collisions_name_both_original_spellings(mapping: str) -> None:
    target = build_inventory({}, {})
    aliases = {"Ruff": "1", "ruff": "1"}
    with pytest.raises(ValueError) as error:
        if mapping == "locked_digests":
            assess_impact("version=1", [], target, locked_digests=aliases)
        elif mapping == "locked_tools":
            assess_impact("version=1", [], target, locked_tools=aliases)
        else:
            assess_impact("version=1", [], target, reviewed_tools=aliases)
    assert "Ruff" in str(error.value)
    assert "ruff" in str(error.value)


@pytest.mark.parametrize(
    "text, identity, field",
    [
        ('[[package]]\nversion="1"', "package entry 0", "name"),
        ('[[package]]\nname="bridge"', "bridge", "version"),
        ('[[package]]\nname="bridge"\nversion="1"\ndependencies=[{}]', "dependency entry 0", "name"),
    ],
)
def test_incomplete_lock_identities_name_the_entry(text: str, identity: str, field: str) -> None:
    result = assess_impact(text, ["bridge"], build_inventory({}, {}))
    assert not result.certain
    assert any(identity in reason and f"missing {field}" in reason for reason in result.reasons)


def test_unparsable_root_requirements_keep_raw_text_out_of_entry_ids() -> None:
    raw = "../invalid requirement\n[extra]"
    target = build_inventory({}, {})
    result = assess_impact("version=1", [raw], target)
    entry = result.to_entries(".")[0]
    assert not result.certain
    assert "requirement:" in entry.id
    assert raw not in entry.id
    assert entry.before == raw
    assert result == assess_impact("version=1", [raw], target)


@pytest.mark.parametrize("conditional", [False, True])
def test_absent_registry_extra_blocks_when_known_closure_reaches_shelf(lock: str, *, conditional: bool) -> None:
    bridge = '[[package]]\nname="bridge"\nversion="1"\ndependencies=[{name="child"}]\n'
    target = build_inventory({"packages/child/pyproject.toml": '[project]\nname="child"\nversion="2"'}, {})
    requirement = "bridge[x]" + ("; python_version > '3'" if conditional else "")
    result = assess_impact(bridge + lock.removeprefix("version = 1\n"), [requirement], target)
    assert not result.certain
    assert any("bridge[x]" in reason and "selected extra absent" in reason for reason in result.reasons)
    assert any(row.package == "child" and row.reason == "version changed" for row in result.changes)


def test_invalid_optional_metadata_keeps_known_held_and_target_dependencies(lock: str) -> None:
    text = lock.replace('extra = [{name="optional"}]', 'extra = "invalid"')
    target = build_inventory(
        {
            "packages/parent/pyproject.toml": '[project]\nname="parent"\nversion="2"\ndependencies=["optional"]',
            **{f"packages/{name}/pyproject.toml": f'[project]\nname="{name}"\nversion="2"' for name in ("child", "optional")},
        },
        {},
    )
    result = assess_impact(text, ["parent[extra]; python_version > '3'"], target)
    assert not result.certain
    assert any("parent" in reason and "expected lock dependency array" in reason for reason in result.reasons)
    assert {row.package for row in result.changes if row.reason == "version changed"} == {"parent", "child", "optional"}


def test_invalid_requirement_ids_and_entries_are_stable_under_reordering() -> None:
    requirements = ["???", "???", "../bad", "?" + "long invalid text " * 100]
    target = build_inventory({}, {})
    result = assess_impact("version=1", requirements, target)
    assert len(result.changes) == 4
    assert len({row.package for row in result.changes}) == 4
    assert all(len(row.package) <= 80 for row in result.changes)
    assert result.to_entries(".") == assess_impact("version=1", list(reversed(requirements)), target).to_entries(".")


def test_requirement_tracing_deliberately_ignores_version_constraint_syntax(lock: str) -> None:
    target = build_inventory({"packages/child/pyproject.toml": '[project]\nname="child"\nversion="2"'}, {})
    assert assess_impact(lock, ["child>=not-a-version"], target) == assess_impact(lock, ["child"], target)


def test_direct_inventory_policy_aliases_cannot_silently_overwrite() -> None:
    target = Inventory((), ReleasePolicy((("Old_Name", "new"), ("old-name", "other"))))
    with pytest.raises(ValueError, match="normalize to the same name"):
        assess_impact("version=1", [], target)


def test_absent_extra_blocks_when_another_selected_extra_reaches_shelf(lock: str) -> None:
    bridge = '[[package]]\nname="bridge"\nversion="1"\n[package.optional-dependencies]\ny=[{name="child"}]\n'
    target = build_inventory({"packages/child/pyproject.toml": '[project]\nname="child"\nversion="2"'}, {})
    result = assess_impact(bridge + lock.removeprefix("version = 1\n"), ["bridge[x,y]"], target)
    assert any("bridge[x]" in reason and "selected extra absent" in reason for reason in result.reasons)


def test_closure_failure_names_the_failed_descendant_and_keeps_target_edges(lock: str) -> None:
    bridge = '[[package]]\nname="bridge"\nversion="1"\ndependencies=[{name="parent", extra=["extra"]}]\n'
    text = lock.replace('extra = [{name="optional"}]', 'extra = "invalid"')
    target = build_inventory({"packages/parent/pyproject.toml": '[project]\nname="parent"\nversion="2"\ndependencies=["optional"]'}, {})
    result = assess_impact(bridge + text.removeprefix("version = 1\n"), ["bridge; python_version > '3'"], target)
    assert any("runtime:parent: invalid dependency metadata" in reason for reason in result.reasons)
    assert not any("bridge: invalid dependency metadata" in reason for reason in result.reasons)
    assert any(row.package == "optional" for row in result.changes)


@pytest.mark.parametrize("recorded", [False, True])
@pytest.mark.parametrize("requirements", [["parent"], ["httpx[socks]", "parent"]])
@pytest.mark.parametrize("optional", [False, True])
def test_target_introduced_registry_extra_with_absent_lock_group_blocks(requirements: list[str], *, recorded: bool, optional: bool) -> None:
    text = """[[package]]
name="parent"
version="1"
source={git="https://github.com/yoselabs/shelf#old"}
dependencies=[{name="httpx", extra=["socks"]}]
[[package]]
name="httpx"
version="1"
source={registry="https://pypi.org/simple"}
"""
    manifest = '[project]\nname="parent"\nversion="2"\ndependencies=["httpx[socks]"]'
    if optional:
        text = text.replace(
            'dependencies=[{name="httpx", extra=["socks"]}]', '[package.optional-dependencies]\nx=[{name="httpx", extra=["socks"]}]'
        )
        manifest = manifest.replace('dependencies=["httpx[socks]"]', '[project.optional-dependencies]\nx=["httpx[socks]"]')
        requirements = [item.replace("parent", "parent[x]") for item in requirements]
    target = build_inventory({"packages/parent/pyproject.toml": manifest}, {})
    if not recorded:
        text = text.replace('dependencies=[{name="httpx", extra=["socks"]}]\n', "")
        text = text.replace('x=[{name="httpx", extra=["socks"]}]\n', "x=[]\n")
    result = assess_impact(text, requirements, target)
    blocked = not recorded or "httpx[socks]" in requirements
    assert result.certain is not blocked
    assert any("httpx[socks]" in reason and "selected extra absent" in reason for reason in result.reasons) is blocked


def test_lock_recorded_registry_extra_with_absent_group_is_informational() -> None:
    text = """[[package]]
name="app"
version="1"
dependencies=[{name="bridge", extra=["x"]}]
[[package]]
name="bridge"
version="1"
source={registry="https://pypi.org/simple"}
"""
    result = assess_impact(text, ["app"], build_inventory({}, {}))
    assert result.certain
    assert len(result.changes) == 1
    assert "bridge[x]" in result.changes[0].reason
    assert not result.changes[0].blocked
