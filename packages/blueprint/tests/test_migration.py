"""Supplied migration entries and the existing plan's output contract."""

from __future__ import annotations

import json
from dataclasses import asdict, replace

import pytest
from blueprint import plan, report
from blueprint.facts import Fact
from blueprint.migration import Entry
from blueprint.model import FixedBy, Profile, Verdict
from blueprint.runner import Row, Run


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


def test_empty_migration_preserves_plan_text_json_and_brief() -> None:
    run = audit()
    value = plan.build(run, [], target="target", projects=("backend",))
    assert value.run is run
    assert value.entries == value.blockers == ()
    assert plan.text(value) == LEGACY_TEXT
    assert plan.text(run) == LEGACY_TEXT
    assert plan.as_json(value) == LEGACY_JSON
    assert plan.as_json(run) == LEGACY_JSON
    assert report.gate(value.run) == LEGACY_BRIEF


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
    assert data["digest"] == value.digest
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
LEGACY_BRIEF = (
    "blueprint: a problem\n"
    "blueprint: warning: a notice\n"
    "blueprint: ⚠️ owner -- failing: old -> new\n"
    "blueprint: ❌ agent -- failing: old -> new\n"
    "blueprint: ❌ auto -- failing: old -> new\n"
    "blueprint: 0/3 passing (set original-set)"
)
