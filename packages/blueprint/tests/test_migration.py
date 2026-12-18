"""Supplied migration entries and the existing plan's output contract."""

from __future__ import annotations

import json
from dataclasses import asdict, replace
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


def test_empty_migration_preserves_plan_text_and_json() -> None:
    run = audit()
    value = plan.build(run, [], target="target", projects=("backend",))
    assert value.run is run
    assert value.entries == value.blockers == ()
    assert plan.text(value) == LEGACY_TEXT
    assert plan.text(run) == LEGACY_TEXT
    assert plan.as_json(value) == LEGACY_JSON
    assert plan.as_json(run) == LEGACY_JSON


def test_live_empty_plan_preserves_output_without_building_a_migration(monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected_build(*args: object, **kwargs: object) -> MigrationPlan:
        pytest.fail("empty live output must not build a migration or compute its target and digest")

    monkeypatch.setattr(plan, "build", unexpected_build)
    assert plan.text(audit()) == LEGACY_TEXT
    assert plan.as_json(audit()) == LEGACY_JSON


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


def test_supplied_migration_entries_have_the_same_order_and_meaning_in_both_views() -> None:
    run = replace(audit(), rows=(), problems=())
    entries = supplied_entries()
    value = plan.build(run, entries, target="new-tag", projects=("backend",))
    entries.clear()
    assert value.run.exit_code == 0
    assert [entry.id for entry in value.entries] == ["pin", "runtime", "decision"]
    data = json.loads(plan.as_json(value))
    assert data["target"] == value.target
    assert data["projects"] == list(value.projects)
    assert data["entries"] == [asdict(entry) for entry in value.entries]
    assert "digest" not in data
    assert data["blockers"] == [asdict(value.entries[2])]
    assert value.blockers == (value.entries[2],)
    output = plan.text(value)
    assert output.index("`pin`") < output.index("`runtime`") < output.index("`decision`")
    for entry in value.entries:
        assert f"`{entry.id}` ({entry.kind}, {entry.status}) project `{entry.project}`" in output
        assert f"file `{entry.file}`, selector `{entry.selector}`: {json.dumps(entry.before)} -> {json.dumps(entry.after)}" in output
        assert f"reason: {entry.reason}" in output
        assert f"decision `{entry.decision_id}`, requires approval: {str(entry.requires_approval).lower()}" in output
    assert "blockers (1):" in output
    assert "backend/removal" in output.split("blockers (1):")[1]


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
    data = json.loads(plan.as_json(value))
    assert data["entries"] == [asdict(entry) for entry in value.entries]
    assert data["blockers"] == []
    assert data["digest"] == value.digest
    assert value.digest in plan.text(value)
    note = "release impact unknown: no packaged release inventory"
    assert [entry.reason for entry in value.entries].count(note) == 1
    assert note in plan.text(value)
    manifest.write_bytes(manifest.read_bytes() + b"# consumer comment\r\n")
    assert value.digest != plan.build(run, repo=tmp_path, target="blueprint-v1").digest


def test_live_repo_without_shelf_entries_preserves_literal_output(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "foreign"\n', encoding="utf-8")
    value = plan.build(audit(), repo=tmp_path, target="target")
    assert value.entries == ()
    assert plan.text(value) == LEGACY_TEXT
    assert plan.as_json(value) == LEGACY_JSON


def test_live_rename_proposals_are_manual_and_block_the_entire_decision(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.sources]\nany-gate = { git = "https://github.com/yoselabs/shelf", '
        'subdirectory = "packages/any-gate", tag = "blueprint-v0.1" }\n',
        encoding="utf-8",
    )
    value = plan.build(audit(), repo=tmp_path, target="blueprint-v1")
    assert any("needs_manual" in entry.reason for entry in value.blockers)
    assert all(entry.status == "blocked" for entry in value.entries if entry.requires_approval)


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
    assert "blocked: nothing to approve" in plan.text(value)
    assert "digest `" not in plan.text(value)


def test_text_counts_migration_decisions_with_audit_owner_requests() -> None:
    value = plan.build(audit(), supplied_entries()[:1], target="new-tag")
    output = plan.text(value)
    assert "need from the owner: 2 " in output
    assert "blueprint apply --approve <digest of bare blueprint>" in output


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


@pytest.mark.parametrize("entries", [supplied_entries()[2:], supplied_entries()])
def test_blocked_plan_offers_no_migration_approval(entries: list[Entry]) -> None:
    value = plan.build(audit(), entries, target="target")
    assert "digest" not in json.loads(plan.as_json(value))
    output = plan.text(value)
    assert "need from the owner: 1 " in output
    assert "blueprint apply --approve" not in output
    assert "digest `" not in output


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


LEGACY_TEXT = (
    "plan: checkpoint set `original-set`\n"
    "\n"
    "| layer | concern | ✅ | ❌ | ⚠️ | 🔒 | first to fix |\n"
    "|---|---|---|---|---|---|---|\n"
    "| Generic: any repo | map | 0 | 2 | 1 | 0 | `owner`: old |\n"
    "\n"
    "note: a notice\n"
    "\n"
    "auto (1): run the engine's remediation as written, after the owner's yes\n"
    "- `auto`: old -> new\n"
    "\n"
    "agent (1): do them or delegate one worker per concern, after the owner's yes\n"
    "- `agent`: old -> new\n"
    "\n"
    "owner (1): one decision per row, asked for that row by name, your default worded so a plain yes accepts it\n"
    "- `owner`: old -> new\n"
    "\n"
    "to classify (1): judge each before showing the plan (`[[profile.classified]]` or `[[profile.rejected]]`)\n"
    "- cli (`pyproject.toml`)\n"
    "\n"
    "need from the owner: 1 (ask at most 3 at once, each with your default)\n"
    "- `owner`"
)
LEGACY_JSON = (
    "{\n"
    '  "auto": [\n'
    "    {\n"
    '      "id": "auto",\n'
    '      "concern": "map",\n'
    '      "layer": "generic",\n'
    '      "evidence": "old",\n'
    '      "remediation": "new",\n'
    '      "blueprint_gap": "false"\n'
    "    }\n"
    "  ],\n"
    '  "agent": [\n'
    "    {\n"
    '      "id": "agent",\n'
    '      "concern": "map",\n'
    '      "layer": "generic",\n'
    '      "evidence": "old",\n'
    '      "remediation": "new",\n'
    '      "blueprint_gap": "false"\n'
    "    }\n"
    "  ],\n"
    '  "owner": [\n'
    "    {\n"
    '      "id": "owner",\n'
    '      "concern": "map",\n'
    '      "layer": "generic",\n'
    '      "evidence": "old",\n'
    '      "remediation": "new",\n'
    '      "blueprint_gap": "false"\n'
    "    }\n"
    "  ],\n"
    '  "notices": [\n'
    '    "a notice"\n'
    "  ],\n"
    '  "to_classify": [\n'
    '    "cli (`pyproject.toml`)"\n'
    "  ],\n"
    '  "set_hash": "original-set"\n'
    "}"
)
