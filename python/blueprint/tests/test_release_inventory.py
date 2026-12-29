from __future__ import annotations

import json
from dataclasses import FrozenInstanceError
from typing import TYPE_CHECKING

import pytest
from blueprint.release_inventory import Inventory, ReleasePolicy, build_inventory

if TYPE_CHECKING:
    from pathlib import Path


def test_inventory_accepts_python_language_workspace_members() -> None:
    inventory = build_inventory({"python/sample/pyproject.toml": '[project]\nname="sample"\nversion="1"'}, {})
    assert inventory.packages[0].subdirectory == "python/sample"
    assert Inventory.from_json(inventory.to_json()) == inventory


def test_inventory_is_deterministic_and_checks_unexplained_removals(tmp_path: Path) -> None:
    manifest = tmp_path / "packages" / "sample" / "pyproject.toml"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        """[project]
name = "sample"
version = "2.0"
dependencies = ["child>=1"]
[project.optional-dependencies]
test = ["optional"]
[dependency-groups]
dev = ["pytest", {include-group = "lint"}]
lint = ["ruff"]
""",
        encoding="utf-8",
    )
    manifests = {"packages/sample/pyproject.toml": manifest.read_text(encoding="utf-8")}
    files = {"sample": {"src/sample.py": b"value = 1\n"}}
    inventory = build_inventory(manifests, files)
    assert Inventory.from_json(inventory.to_json()) == inventory
    package = inventory.packages[0]
    assert package.dependencies == ("child>=1",)
    assert dict(package.optional)["test"] == ("optional",)
    assert dict(package.groups)["dev"] == ("pytest", "ruff")
    assert package.subdirectory == "packages/sample"
    assert len(package.content_digest or "") == 64
    assert inventory.to_json() == build_inventory(manifests, files).to_json()
    assert build_inventory({}, {}).removal_problems(inventory, "") == ("sample: absent without removed/renamed record",)
    assert build_inventory({}, {}).removal_problems(inventory, '[removed]\nsample = {at="2", use="other"}') == ()
    successor = build_inventory({"packages/other/pyproject.toml": '[project]\nname="other"\nversion="1"'}, {})
    assert successor.removal_problems(inventory, '[renamed]\nsample="other"') == ()
    assert build_inventory(manifests, {"sample": {"src/sample.py": b"changed"}}).to_json() != inventory.to_json()


@pytest.mark.parametrize("files", [{}, {"sample": {}}])
def test_missing_or_empty_tracked_file_lists_have_unknown_content(files: dict[str, dict[str, bytes]]) -> None:
    inventory = build_inventory({"packages/sample/pyproject.toml": '[project]\nname="sample"\nversion="1"'}, files)
    assert inventory.packages[0].content_digest is None


def test_rename_destination_must_be_live_and_removal_must_be_absent() -> None:
    inventory = build_inventory({"packages/sample/pyproject.toml": '[project]\nname="sample"\nversion="1"'}, {})
    problems = inventory.removal_problems(inventory, '[renamed]\nold="missing"\n[removed]\nsample={at="2", use="other"}')
    assert any("old" in problem and "missing" in problem for problem in problems)
    assert any("sample" in problem and "still live" in problem for problem in problems)


@pytest.mark.parametrize(
    "policy",
    [
        "[renamed]\nold=12",
        '[removed]\nold="new"',
        '[removed]\nold={at=2, use="new"}',
        '[removed]\nold={at="2", use=["new"]}',
    ],
)
def test_removal_map_rejects_wrong_row_types(policy: str) -> None:
    with pytest.raises(TypeError):
        build_inventory({}, {}).removal_problems(build_inventory({}, {}), policy)
    with pytest.raises(TypeError):
        build_inventory({}, {}, removal_map=policy)


@pytest.mark.parametrize("policy", ['[removed]\nold={at="2"}', '[removed]\nold={use="new"}', '[renamed]\nold=""'])
def test_removal_map_rejects_incomplete_rows(policy: str) -> None:
    with pytest.raises(ValueError):
        build_inventory({}, {}).removal_problems(build_inventory({}, {}), policy)


def test_inventory_serialization_preserves_deterministic_release_policy() -> None:
    manifests = {"packages/new/pyproject.toml": '[project]\nname="new"\nversion="1"'}
    first = build_inventory(manifests, {}, removal_map='[renamed]\nOld="New"\n[removed]\ngone={at="2", use="new"}')
    second = build_inventory(manifests, {}, removal_map='[removed]\ngone={use="new", at="2"}\n[renamed]\nold="new"')
    assert first.to_json() == second.to_json()
    assert first.to_json() != build_inventory(manifests, {}).to_json()
    assert Inventory.from_json(first.to_json()) == first


@pytest.mark.parametrize("text", ["{", "{}", '{"packages":{},"policy":{"renamed":[]}}'])
def test_inventory_json_rejects_invalid_documents(text: str) -> None:
    with pytest.raises(ValueError):
        Inventory.from_json(text)


@pytest.mark.parametrize("field, value", [("version", 1), ("dependencies", "child"), ("content_digest", 12)])
def test_inventory_json_rejects_invalid_field_types(field: str, value: object) -> None:
    payload = json.loads(build_inventory({"packages/sample/pyproject.toml": '[project]\nname="sample"\nversion="1"'}, {}).to_json())
    payload["packages"]["sample"][field] = value
    with pytest.raises(TypeError):
        Inventory.from_json(json.dumps(payload))


@pytest.mark.parametrize(
    "field, value",
    [
        ("name", "other"),
        ("version", ""),
        ("subdirectory", "../sample"),
        ("subdirectory", "packages/.."),
        ("content_digest", "bad"),
        ("optional", [["extra"]]),
    ],
)
def test_inventory_json_rejects_invalid_package_values(field: str, value: object) -> None:
    payload = json.loads(build_inventory({"packages/sample/pyproject.toml": '[project]\nname="sample"\nversion="1"'}, {}).to_json())
    payload["packages"]["sample"][field] = value
    with pytest.raises(ValueError):
        Inventory.from_json(json.dumps(payload))


def test_inventory_json_restores_canonical_package_and_dependency_order() -> None:
    manifests = {
        f"packages/{name}/pyproject.toml": f'[project]\nname="{name}"\nversion="1"\ndependencies=["b", "a"]' for name in ("z", "a")
    }
    inventory = build_inventory(manifests, {})
    payload = json.loads(inventory.to_json())
    payload["packages"] = dict(reversed(payload["packages"].items()))
    payload["packages"]["z"]["dependencies"].reverse()
    assert Inventory.from_json(json.dumps(payload)) == inventory


def test_inventory_json_canonicalizes_policy_names() -> None:
    inventory = build_inventory({"packages/new/pyproject.toml": '[project]\nname="new"\nversion="1"'}, {})
    payload = json.loads(inventory.to_json())
    payload["policy"] = {"renamed": [["Old_Name", "New"]], "removed": [["Gone_Name", "1", "Use_This"]]}
    parsed = Inventory.from_json(json.dumps(payload))
    assert parsed.policy.renamed == (("old-name", "new"),)
    assert parsed.policy.removed == (("gone-name", "1", "Use_This"),)


@pytest.mark.parametrize(
    "policy, renamed, removed, label",
    [
        ('[renamed]\nOld_Name="new"\nold-name="new"', [["Old_Name", "new"], ["old-name", "new"]], [], "rename"),
        (
            '[removed]\nOld_Name={at="1",use="new"}\nold-name={at="2",use="new"}',
            [],
            [["Old_Name", "1", "new"], ["old-name", "2", "new"]],
            "removal",
        ),
    ],
)
def test_policy_loaders_reject_canonical_key_collisions(
    policy: str, renamed: list[list[str]], removed: list[list[str]], label: str
) -> None:
    reason = f"duplicate inventory {label} key"
    with pytest.raises(ValueError, match=reason):
        ReleasePolicy.from_text(policy)
    with pytest.raises(ValueError, match=reason):
        Inventory.from_json(json.dumps({"packages": {}, "policy": {"renamed": renamed, "removed": removed}}))


@pytest.mark.parametrize(
    "renamed, removed",
    [
        ([["old", "missing"]], []),
        ([["new", "new"]], []),
        ([["Old_Name", "new"], ["old-name", "new"]], []),
        ([["old", "new"]], [["old", "1", "new"]]),
        ([], [["new", "1", "other"]]),
        ([["a", "b"], ["b", "new"]], []),
    ],
)
def test_inventory_json_rejects_invalid_policy(renamed: list[list[str]], removed: list[list[str]]) -> None:
    inventory = build_inventory({"packages/new/pyproject.toml": '[project]\nname="new"\nversion="1"'}, {})
    payload = json.loads(inventory.to_json())
    payload["policy"] = {"renamed": renamed, "removed": removed}
    with pytest.raises(ValueError):
        Inventory.from_json(json.dumps(payload))


@pytest.mark.parametrize(
    "text",
    [
        '{"packages":{},"packages":{},"policy":{"renamed":[],"removed":[]}}',
        '{"packages":{},"policy":{"renamed":[],"renamed":[],"removed":[]}}',
    ],
)
def test_inventory_json_rejects_duplicate_object_keys(text: str) -> None:
    with pytest.raises(ValueError, match="duplicate"):
        Inventory.from_json(text)


def test_inventory_json_reports_all_duplicate_object_keys() -> None:
    with pytest.raises(ValueError) as error:
        Inventory.from_json('{"packages":{},"packages":{},"policy":{},"policy":{}}')
    assert "packages" in str(error.value)
    assert "policy" in str(error.value)


def test_removal_validation_uses_the_inventory_policy_unless_explicitly_overridden() -> None:
    previous = build_inventory({"packages/old/pyproject.toml": '[project]\nname="old"\nversion="1"'}, {})
    target = build_inventory({}, {}, removal_map='[removed]\nold={at="2", use="new"}')
    assert target.removal_problems(previous) == ()
    assert target.removal_problems(previous, None) == ()
    assert target.removal_problems(previous, "") == ("old: absent without removed/renamed record",)


@pytest.mark.parametrize(
    "policy, reason",
    [
        ('[renamed]\nNew="new"', "self-rename"),
        ('[renamed]\nOld="new"\n[removed]\nold={at="2", use="new"}', "both renamed and removed"),
    ],
)
def test_contradictory_release_policy_is_rejected(policy: str, reason: str) -> None:
    target = build_inventory({"packages/new/pyproject.toml": '[project]\nname="new"\nversion="1"'}, {}, removal_map=policy)
    assert any(reason in problem for problem in target.removal_problems(target))


@pytest.mark.parametrize("manifest", ["", '[project]\nversion="1"', '[project]\nname="sample"'])
def test_missing_manifest_identity_is_a_named_value_error(manifest: str) -> None:
    path = "packages/sample/pyproject.toml"
    with pytest.raises(ValueError, match=path):
        build_inventory({path: manifest}, {})


@pytest.mark.parametrize("manifest", ["project=[]", '[project]\nname=12\nversion="1"', '[project]\nname="sample"\nversion=12'])
def test_invalid_manifest_identity_types_raise_type_error(manifest: str) -> None:
    with pytest.raises(TypeError):
        build_inventory({"packages/sample/pyproject.toml": manifest}, {})


def test_rename_old_names_must_be_absent_from_the_live_inventory() -> None:
    manifests = {f"packages/{name}/pyproject.toml": f'[project]\nname="{name}"\nversion="1"' for name in ("old", "new")}
    target = build_inventory(manifests, {}, removal_map='[renamed]\nold="new"')
    assert any("old" in problem and "old name still live" in problem for problem in target.removal_problems(target))


def test_rename_chains_are_invalid_even_with_live_destinations() -> None:
    manifests = {f"packages/{name}/pyproject.toml": f'[project]\nname="{name}"\nversion="1"' for name in ("b", "c")}
    target = build_inventory(manifests, {}, removal_map='[renamed]\na="b"\nb="c"')
    assert any("rename chain" in problem and "a -> b -> c" in problem for problem in target.removal_problems(target))


@pytest.mark.parametrize("attribute", ["packages", "policy"])
def test_cached_inventory_contains_only_immutable_values_and_changed_text_is_read(attribute: str) -> None:
    first = Inventory.from_json('{"packages":{},"policy":{"renamed":[],"removed":[]}}')
    assert first.packages == ()
    with pytest.raises(FrozenInstanceError):
        setattr(first, attribute, ())
    changed = Inventory.from_json('{"packages":{},"policy":{"renamed":[],"removed":[["old","2026-01-01","new"]]}}')
    assert changed.policy.removed != first.policy.removed
