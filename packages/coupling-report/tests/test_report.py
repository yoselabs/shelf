"""The report finds exactly the clots the fixture code base plants, and says every number is static."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

import pytest
from coupling_report import SCHEMA_VERSION, build_report, render_markdown

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from coupling_report.model import Report


@pytest.fixture(scope="module")
def report(shop_root: Path) -> Report:
    return build_report([shop_root / "src"], ["shop"], [shop_root / "tests"])


def _section_items(report: Report, section: str) -> list[dict[str, object]]:
    body = cast("Mapping[str, Mapping[str, list[dict[str, object]]]]", report)[section]
    return body["items"]


def test_header_is_versioned_and_static(report: Report) -> None:
    assert report["schema_version"] == SCHEMA_VERSION
    assert report["packages"] == ["shop"]
    assert report["basis"] == "static"
    for section in ("totals", "module_cycles", "folder_cycles", "hubs", "prefix_groups", "composition_roots", "contracts"):
        assert report[section]["basis"] == "static", section
    assert "upper bound" in report["note"]
    assert "never a test-selection key" in report["note"]


def test_module_cycles_find_the_planted_pairs(report: Report) -> None:
    cycles = sorted(cast("list[str]", c["modules"]) for c in _section_items(report, "module_cycles"))
    assert cycles == [["shop.services.ping", "shop.services.pong"], ["shop.store.x", "shop.store.y"]]


def test_folder_cycles_collapse_a_prefix_group_and_name_the_parent(report: Report) -> None:
    items = _section_items(report, "folder_cycles")
    assert [(c["parent"], c["units"], c["kind"]) for c in items] == [
        ("shop.services", ["shop.services.ping", "shop.services.pong"], "mutual"),
        ("shop.store", ["shop.store.x", "shop.store.y"], "mutual"),
    ]
    assert all(c["pattern"] == "mutual-pair" for c in items)


def test_hub_is_the_unit_five_siblings_import(report: Report) -> None:
    hubs = _section_items(report, "hubs")
    assert [(h["unit"], h["fan_in"]) for h in hubs] == [("shop.services.base", 5)]
    assert hubs[0]["importers"] == [
        "shop.services.m1",
        "shop.services.m2",
        "shop.services.m3",
        "shop.services.m4",
        "shop.services.report_*",
    ]


def test_flat_prefix_group_of_three_is_a_subpackage_candidate(report: Report) -> None:
    groups = _section_items(report, "prefix_groups")
    assert groups == [
        {
            "pattern": "flat-prefix-group",
            "parent": "shop.services",
            "prefix": "report",
            "modules": ["shop.services.report_a", "shop.services.report_b", "shop.services.report_c"],
            "candidate_package": "shop.services.report",
            "existing_package": False,
        }
    ]


def test_composition_root_lists_the_tests_importing_it(report: Report) -> None:
    roots = _section_items(report, "composition_roots")
    assert len(roots) == 1
    root = roots[0]
    assert root["module"] == "shop.app"
    assert root["layer"] == "shop.app"
    assert root["reaches"] == {"shop.services": 4}
    assert root["tests"] == ["tests/test_app.py"]
    assert root["pattern"] == "composition-root"
    assert report["composition_roots"]["shared_base_layers"] == []


def test_contract_offenders_are_the_import_lines_a_draft_would_flag(report: Report) -> None:
    independence = {c["parent"]: c for c in _section_items(report, "contracts") if c["type"] == "independence"}
    services = independence["shop.services"]
    assert services["count"] == 7
    assert services["blocked_by_flat_prefix_groups"] == ["shop.services.report_*"]
    first = cast("list[dict[str, object]]", services["offenders"])[0]
    assert set(first) == {"importer", "imported", "line", "text"}
    assert first["importer"] == "shop.services.m1"
    assert first["imported"] == "shop.services.base"
    assert first["line"] == 1
    layers = {c["parent"]: c for c in _section_items(report, "contracts") if c["type"] == "layers"}
    assert set(layers) == {"shop.services", "shop.store"}
    assert layers["shop.store"]["count"] == 1


def test_report_is_deterministic_and_json_clean(shop_root: Path, report: Report) -> None:
    again = build_report([shop_root / "src"], ["shop"], [shop_root / "tests"])
    assert json.dumps(again, sort_keys=True) == json.dumps(report, sort_keys=True)


def test_markdown_summary_leads_with_the_static_caveat(report: Report) -> None:
    text = render_markdown(report)
    assert "upper bound" in text[:600]
    assert "shop.services.base" in text
    assert "shop.app" in text
    assert "report_*" in text
