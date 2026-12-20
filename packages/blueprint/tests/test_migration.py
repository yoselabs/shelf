"""Supplied migration entries and the existing plan's output contract."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Literal, cast

import pytest
from blueprint import migration_snapshot, plan, shelf_sources
from blueprint.facts import Fact
from blueprint.migration import Entry, MigrationPlan
from blueprint.model import FixedBy, Profile, Verdict
from blueprint.runner import Row, Run

if TYPE_CHECKING:
    from pathlib import Path


def audit() -> Run:
    profile = Profile("library", (), (), (), None, facts=(Fact("cli", "pyproject.toml"),))
    rows = tuple(
        Row(kind.value, "map", "a statement", Verdict.FAILING, False, False, "old", "new", kind, project="backend")
        for kind in (FixedBy.OWNER, FixedBy.AGENT, FixedBy.AUTO)
    )
    return Run(profile, "original-set", rows, ("a problem",), notices=("a notice",))


def supplied_entries() -> list[Entry]:
    return [
        Entry(
            "pin",
            "backend",
            "dependency",
            "backend/pyproject.toml",
            "tool.uv.sources.any-agent.tag",
            "old-tag",
            "new-tag",
            "shared shelf snapshot",
            True,
            "backend/shelf-snapshot",
            "ready",
        ),
        Entry(
            "runtime",
            "backend",
            "runtime",
            "backend/uv.lock",
            "any-agent",
            "0.24.0",
            "0.31.0",
            "runtime consequence",
            False,
            "backend/shelf-snapshot",
            "informational",
        ),
        Entry(
            "decision",
            "backend",
            "decision",
            "backend/pyproject.toml",
            "removed-package",
            "held",
            "review",
            "owner must choose",
            True,
            "backend/removal",
            "blocked",
        ),
    ]


def test_empty_migration_has_no_entries_or_blockers() -> None:
    run = audit()
    value = plan.build(run, [], target="target", projects=("backend",))
    assert value.run is run
    assert value.entries == value.blockers == ()


@pytest.mark.parametrize(("field", "invalid"), [("kind", "bogus"), ("status", "Blocked"), ("status", "bogus")])
def test_entries_reject_unknown_kind_or_status(field: str, invalid: str) -> None:
    with pytest.raises(ValueError) as error:
        # Deliberately cross the static type boundary to exercise validation of external values.
        if field == "kind":
            replace(supplied_entries()[2], kind=cast("Literal['file']", invalid))
        else:
            replace(supplied_entries()[2], status=cast("Literal['ready']", invalid))
    assert field in str(error.value)
    assert repr(invalid) in str(error.value)


@pytest.mark.parametrize("kind", ["file", "dependency", "tool", "runtime", "decision"])
@pytest.mark.parametrize("decision_id", ["", "  "])
def test_approval_entries_require_a_decision(
    kind: Literal["file", "dependency", "tool", "runtime", "decision"],
    decision_id: str,
) -> None:
    with pytest.raises(ValueError, match="decision_id"):
        replace(supplied_entries()[2], kind=kind, decision_id=decision_id)


@pytest.mark.parametrize("kind", ["file", "dependency", "tool"])
def test_mutating_entries_require_a_decision_even_without_an_approval_flag(kind: Literal["file", "dependency", "tool"]) -> None:
    with pytest.raises(ValueError, match="decision_id"):
        replace(supplied_entries()[0], kind=kind, requires_approval=False, decision_id="")


def test_runtime_information_and_unchanged_files_need_no_decision() -> None:
    note = replace(supplied_entries()[1], decision_id="")
    unchanged = replace(supplied_entries()[0], before="same", after="same", requires_approval=False, decision_id="")
    value = plan.build(audit(), [note, unchanged], target="target")
    assert value.entries == (note, unchanged)
    assert value.blockers == ()


def test_direct_migration_construction_copies_lists_before_hashing_and_classifying_blockers() -> None:
    projects = ["backend"]
    entries = supplied_entries()
    value = MigrationPlan(audit(), "target", cast("tuple[str, ...]", projects), entries)
    digest = value.digest
    expected = tuple(entries)
    projects.append("frontend")
    entries.clear()
    assert value.projects == ("backend",)
    assert value.entries == expected
    assert value.blockers == (expected[2],)
    assert value.digest == digest
    assert value.digest == MigrationPlan(value.run, value.target, value.projects, value.entries).digest


def test_migration_digest_has_a_fixed_canonical_form() -> None:
    entry = Entry("note", ".", "runtime", "uv.lock", "pkg", "1", "2", "impact", False, "", "informational")
    assert MigrationPlan(audit(), "blueprint-v1", (".",), (entry,)).digest == "a8b8cf09de478f99"


def test_default_migration_target_comes_from_the_snapshot_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "reviewed-snapshot")
    assert plan.build(audit(), supplied_entries()).target == "reviewed-snapshot"


def test_supplied_migration_entries_keep_their_order_and_meaning() -> None:
    run = replace(audit(), rows=(), problems=())
    entries = supplied_entries()
    value = plan.build(run, entries, target="new-tag", projects=("backend",))
    entries.clear()
    assert value.run.exit_code == 0
    assert [entry.id for entry in value.entries] == ["pin", "runtime", "decision"]
    assert value.blockers == (value.entries[2],)


@pytest.mark.parametrize(
    "changed",
    [
        replace(supplied_entries()[0], id="other"),
        replace(supplied_entries()[0], project="frontend"),
        replace(supplied_entries()[0], kind="file"),
        replace(supplied_entries()[0], file="frontend/pyproject.toml"),
        replace(supplied_entries()[0], selector="other"),
        replace(supplied_entries()[0], before=None),
        replace(supplied_entries()[0], after="other"),
        replace(supplied_entries()[0], reason="other"),
        replace(supplied_entries()[0], requires_approval=False),
        replace(supplied_entries()[0], decision_id="other"),
        replace(supplied_entries()[0], status="blocked"),
    ],
)
def test_migration_digest_covers_every_entry_field(changed: Entry) -> None:
    entries = supplied_entries()
    value = plan.build(audit(), entries, target="target", projects=("backend",))
    assert plan.build(audit(), [changed, *entries[1:]], target="target", projects=("backend",)).digest != value.digest
    assert plan.build(replace(audit(), set_hash="another-run"), entries, target="target", projects=("backend",)).digest == value.digest
    assert len(value.digest) == 16


def test_migration_digest_covers_target_and_project_scope() -> None:
    entries = supplied_entries()
    value = plan.build(audit(), entries, target="target", projects=("backend",))
    assert plan.build(audit(), entries, target="other", projects=("backend",)).digest != value.digest
    assert plan.build(audit(), entries, target="target", projects=("frontend",)).digest != value.digest
    assert plan.build(audit(), list(reversed(entries)), target="target", projects=("backend",)).digest != value.digest


def test_live_green_audit_still_proposes_snapshot_and_binds_original_bytes(tmp_path: Path) -> None:
    manifest = tmp_path / "pyproject.toml"
    manifest.write_bytes(
        b'[tool.uv.sources]\r\nany-agent = { git = "https://github.com/yoselabs/shelf", '
        b'subdirectory = "packages/any-agent", tag = "blueprint-v0.1" }\r\n'
    )
    run = replace(audit(), rows=(), problems=())
    value = plan.build(run, repo=tmp_path, target="blueprint-v1")
    assert run.exit_code == 0
    assert value.entries[0].before == "blueprint-v0.1"
    assert value.entries[0].after == "blueprint-v1"
    assert value.file_snapshots == (("pyproject.toml", manifest.read_bytes()),)
    assert value.digest == plan.build(run, repo=tmp_path, target="blueprint-v1").digest
    assert value.blockers == ()
    assert "no packaged release inventory" not in " ".join(entry.reason for entry in value.entries)
    assert [entry.reason for entry in value.entries if entry.selector == "release-impact"] == [
        "release impact unknown: no uv.lock or pyproject.toml for ."
    ]
    manifest.write_bytes(manifest.read_bytes() + b"# consumer comment\r\n")
    assert value.digest != plan.build(run, repo=tmp_path, target="blueprint-v1").digest


def test_live_repo_without_shelf_entries_proposes_nothing(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "foreign"\n', encoding="utf-8")
    value = plan.build(audit(), repo=tmp_path, target="target")
    assert value.entries == ()


_GIT = "https://github.com/yoselabs/shelf"


def test_a_rename_the_map_expresses_is_approvable_not_manual(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\ndependencies = ["any-gate>=1"]\n[tool.uv.sources]\n'
        f'any-gate = {{ git = "{_GIT}", subdirectory = "packages/any-gate", tag = "blueprint-v0.1" }}\n',
        encoding="utf-8",
    )
    value = plan.build(audit(), repo=tmp_path, target="blueprint-v1")
    assert value.blockers == ()
    assert {entry.selector: (entry.before, entry.after) for entry in value.entries if entry.file} == {
        "tool.uv.sources.any-gate.tag": ("blueprint-v0.1", "blueprint-v1"),
        "tool.uv.sources.any-gate.subdirectory": ("packages/any-gate", "packages/gate-runner"),
        "tool.uv.sources.any-gate": ("any-gate", "gate-runner"),
        "project.dependencies[0]": ("any-gate>=1", "gate-runner>=1"),
    }


def test_a_rename_the_map_cannot_express_blocks_the_whole_decision_with_a_step_to_run(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\ndependencies = ["any-gate", "gate-runner"]\n[tool.uv.sources]\n'
        f'any-gate = {{ git = "{_GIT}", subdirectory = "packages/any-gate", tag = "blueprint-v0.1" }}\n'
        f'gate-runner = {{ git = "{_GIT}", subdirectory = "packages/gate-runner", tag = "blueprint-v0.1" }}\n',
        encoding="utf-8",
    )
    value = plan.build(audit(), repo=tmp_path, target="blueprint-v1")
    assert any("collision" in entry.reason and "step: delete any-gate" in entry.reason for entry in value.blockers)
    assert all(entry.status == "blocked" for entry in value.entries if entry.requires_approval)
    assert not any("needs_manual" in entry.reason for entry in value.blockers)


def test_an_edit_that_is_not_the_maps_derivation_is_manual_with_its_step(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        f'[tool.uv.sources]\nany-gate = {{ git = "{_GIT}", subdirectory = "packages/any-gate", tag = "blueprint-v0.1" }}\n',
        encoding="utf-8",
    )
    value = plan.build(audit(), repo=tmp_path, target="blueprint-v1")
    wrong = replace(next(e for e in value.entries if e.selector == "tool.uv.sources.any-gate"), after="not-the-new-name")
    blocked = plan.build(audit(), [wrong], repo=tmp_path, target="blueprint-v1")
    (entry,) = blocked.blockers
    assert "needs_manual: unsupported edit" in entry.reason
    assert "step: edit tool.uv.sources.any-gate in pyproject.toml from 'any-gate' to 'not-the-new-name'" in entry.reason


def test_discovery_binds_exactly_the_bytes_it_parsed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "pyproject.toml"
    original = (
        b'[tool.uv.sources]\nany-agent = { git = "https://github.com/yoselabs/shelf", '
        b'subdirectory = "packages/any-agent", tag = "blueprint-v0.1" }\n'
    )
    path.write_bytes(original)
    read = migration_snapshot.read_snapshot

    def changed_after_read(repo: Path, filename: str):
        snapshot = read(repo, filename)
        path.write_bytes(original.replace(b"blueprint-v0.1", b"blueprint-v0.2"))
        return snapshot

    monkeypatch.setattr(migration_snapshot, "read_snapshot", changed_after_read)
    value = plan.build(audit(), repo=tmp_path, target="blueprint-v1")
    assert value.file_snapshots == (("pyproject.toml", original),)
    assert value.entries[0].before == "blueprint-v0.1"


@pytest.mark.parametrize("member", ["a", "b"])
def test_scoping_cannot_split_a_workspace_snapshot_decision(tmp_path: Path, member: str) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["a", "b"]\n', encoding="utf-8")
    for name in ("a", "b"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "pyproject.toml").write_text(
            '[tool.uv.sources]\nany-agent = { git = "https://github.com/yoselabs/shelf", '
            'subdirectory = "packages/any-agent", tag = "blueprint-v0.1" }\n',
            encoding="utf-8",
        )
    value = plan.build(audit(), repo=tmp_path, target="blueprint-v1", projects=(member,))
    assert value.blockers
    assert all("decision spans projects outside the scope" in entry.reason for entry in value.blockers)


@pytest.mark.parametrize("projects", ["backend", ("backend", 1)])
def test_projects_reject_invalid_external_types(projects: object) -> None:
    with pytest.raises(TypeError, match="projects"):
        MigrationPlan(audit(), "target", cast("tuple[str, ...]", projects), ())


@pytest.mark.parametrize("decision_id", [None, "", "  "])
@pytest.mark.parametrize("kind", ["runtime", "decision"])
def test_blocked_entries_require_nonempty_decisions(decision_id: str | None, kind: Literal["runtime", "decision"]) -> None:
    with pytest.raises(ValueError, match="decision_id"):
        replace(supplied_entries()[1], kind=kind, status="blocked", decision_id=cast("str", decision_id))


@pytest.mark.parametrize("approval", ["false", "true", 0, 1, None])
def test_approval_requires_a_boolean(approval: object) -> None:
    with pytest.raises(TypeError, match="requires_approval"):
        replace(supplied_entries()[0], requires_approval=cast("bool", approval))


@pytest.mark.parametrize(
    ("snapshots", "identities"),
    [
        ((("a", b""),), ()),
        ((), (("a", (1, 2, 1)),)),
        ((("a", b""),), (("b", (1, 2, 1)),)),
        ((("a", b""), ("a", b"")), (("a", (1, 2, 1)),)),
        ((("a", b""),), (("a", (1, 2, 1)), ("a", (1, 2, 1)))),
        ((("a", b""), ("A", b"")), (("a", (1, 2, 1)), ("A", (1, 2, 1)))),
    ],
)
def test_plan_refuses_ambiguous_or_unmatched_snapshot_identity_keys(
    snapshots: tuple[tuple[str, bytes], ...], identities: tuple[tuple[str, tuple[int, int, int]], ...]
) -> None:
    with pytest.raises(ValueError, match=r"snapshot|identity"):
        MigrationPlan(audit(), "target", (".",), (), snapshots, identities)


def test_projects_reject_a_generator_instead_of_emptying_it() -> None:
    with pytest.raises(TypeError, match="projects"):
        MigrationPlan(audit(), "target", cast("tuple[str, ...]", (name for name in ("backend",))), ())


def test_case_variant_manifest_paths_are_a_refusal_not_a_crash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A case-sensitive repo can hold Pkg/pyproject.toml and pkg/pyproject.toml; the plan builder refuses, the verb reports it.
    from blueprint import shelf_discovery, upgrade  # noqa: PLC0415 -- only this test needs them

    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "0"\n')
    (tmp_path / ".git").mkdir()
    snapshots = tuple(
        migration_snapshot.Snapshot(f"{name}/pyproject.toml", b"", (1, index, 1)) for index, name in enumerate(("Pkg", "pkg"))
    )
    monkeypatch.setattr(shelf_discovery, "discover_snapshot", lambda *_args: shelf_discovery.Discovery((), snapshots))
    outcome = upgrade.pending(tmp_path, {"PATH": ""})
    assert isinstance(outcome, str)
    assert "duplicate file" in outcome


def test_the_digest_names_the_content_not_the_disk_ids_of_the_files() -> None:
    entries = supplied_entries()
    snapshots = (("backend/pyproject.toml", b"a = 1\n"),)
    first = MigrationPlan(audit(), "t", ("backend",), tuple(entries), snapshots, (("backend/pyproject.toml", (1, 2, 3)),))
    second = MigrationPlan(audit(), "t", ("backend",), tuple(entries), snapshots, (("backend/pyproject.toml", (9, 8, 7)),))
    assert first.digest == second.digest  # a file rewritten with the same content is the same plan (D8)


def test_release_impact_comes_from_the_packaged_inventory_and_the_lock(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "app"\nversion = "0"\ndependencies = ["any-agent"]\n[tool.uv.sources]\n'
        'any-agent = { git = "https://github.com/yoselabs/shelf", subdirectory = "packages/any-agent", tag = "blueprint-v0.1" }\n',
        encoding="utf-8",
    )
    (tmp_path / "uv.lock").write_text(
        'version = 1\n[[package]]\nname = "any-agent"\nversion = "0.0.1"\n'
        'source = { git = "https://github.com/yoselabs/shelf?subdirectory=packages/any-agent&tag=blueprint-v0.1#abc" }\n',
        encoding="utf-8",
    )
    value = plan.build(replace(audit(), rows=(), problems=()), repo=tmp_path, target="blueprint-v1")
    impact = [entry for entry in value.entries if entry.kind == "runtime"]
    assert any(entry.before == "0.0.1" and entry.after != "0.0.1" and entry.reason == "version changed" for entry in impact)
    assert all(entry.status == "informational" and not entry.requires_approval for entry in impact)
    assert value.blockers == ()
