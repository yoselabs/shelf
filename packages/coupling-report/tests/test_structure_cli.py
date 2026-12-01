"""`coupling-report report <package-root> --package NAME` writes the JSON report and the Markdown summary."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from coupling_report.cli import build_cli, main
from verb_cli.testing import assert_help_tree

if TYPE_CHECKING:
    from pathlib import Path


def test_report_prints_markdown_by_default(shop_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["report", str(shop_root / "src"), "--package", "shop"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Structure report")
    assert "shop.services.base" in out


def test_report_out_writes_both_files(shop_root: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert main(["report", str(shop_root / "src"), "--package", "shop", "--out", str(out)]) == 0
    data = json.loads((out / "structure-report.json").read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert (out / "structure-report.md").read_text(encoding="utf-8").startswith("# Structure report")


def test_package_defaults_to_every_top_level_package_under_the_root(shop_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["report-json", str(shop_root / "src")]) == 0
    assert json.loads(capsys.readouterr().out)["packages"] == ["shop"]


def test_catalog_prints_the_patterns(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["catalog"]) == 0
    assert {e["id"] for e in json.loads(capsys.readouterr().out)} >= {"flat-prefix-group", "composition-root"}


def test_unknown_flag_is_refused(shop_root: Path) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["report", str(shop_root / "src"), "--nope"])
    assert stop.value.code == 2


@pytest.mark.parametrize("argv", [["--help"], ["report", "--help"], ["catalog", "--help"]])
def test_help_answers_and_changes_nothing(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(argv)
    assert stop.value.code == 0
    assert "usage: coupling-report" in capsys.readouterr().out


def test_every_verb_documents_its_flags() -> None:
    assert_help_tree(build_cli().parser(prog="coupling-report"))
