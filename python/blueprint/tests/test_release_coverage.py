from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint.release_coverage import ReleaseCoverage

if TYPE_CHECKING:
    from pathlib import Path


def test_coverage_and_retry_data_belong_to_one_commit(tmp_path: Path) -> None:
    first = ReleaseCoverage.open(tmp_path, "a", 80)
    first.coverage.write_text("hits")
    first.receipts.write_text('{"receipts": {"suite": ["key"]}}')
    again = ReleaseCoverage.open(tmp_path, "a", 80)
    changed = ReleaseCoverage.open(tmp_path, "b", 80)
    assert again.coverage == first.coverage
    assert again.coverage.read_text() == "hits"
    assert changed.coverage != first.coverage
    assert not changed.coverage.exists()
    assert json.loads(changed.receipts.read_text()) == {}


def test_cross_commit_reuse_requires_a_full_floor_pass(tmp_path: Path) -> None:
    first = ReleaseCoverage.open(tmp_path, "a", 80)
    first.coverage.write_text("hits")
    first.receipts.write_text('{"receipts": {"suite": ["key"]}}')
    first.finish(1)
    assert json.loads(ReleaseCoverage.open(tmp_path, "b", 80).receipts.read_text()) == {}
    first.finish(0)
    changed = ReleaseCoverage.open(tmp_path, "c", 80)
    assert changed.inherited
    assert json.loads(changed.receipts.read_text())["receipts"] == {"suite": ["key"]}
    assert not changed.judge("suite\tkey\n")
    assert changed.judge("suite\tother-key\n")
    assert (tmp_path / "full-pass.json").is_file()


def test_lost_coverage_discards_same_commit_receipts_and_retry(tmp_path: Path) -> None:
    first = ReleaseCoverage.open(tmp_path, "a", 80)
    first.receipts.write_text('{"receipts": {"suite": ["key"]}}')
    first.retry.write_text('{"suite": ["test_a.py::test_bad"]}')
    again = ReleaseCoverage.open(tmp_path, "a", 80)
    assert json.loads(again.receipts.read_text()) == {}
    assert not again.retry.exists()


def test_returning_to_an_older_commit_cannot_revive_its_failed_nodes(tmp_path: Path) -> None:
    first = ReleaseCoverage.open(tmp_path, "a", None)
    first.retry.write_text('{"suite": ["test_a.py::test_bad"]}')
    ReleaseCoverage.open(tmp_path, "b", None)
    again = ReleaseCoverage.open(tmp_path, "a", None)
    assert not again.retry.exists()


def test_an_unreadable_or_lower_floor_record_cannot_authorize_reuse(tmp_path: Path) -> None:
    first = ReleaseCoverage.open(tmp_path, "a", 80)
    first.coverage.write_text("hits")
    first.receipts.write_text('{"receipts": {"suite": ["key"]}}')
    first.finish(0)
    assert not ReleaseCoverage.open(tmp_path, "b", 90).inherited
    (tmp_path / "full-pass.json").write_text("{")
    assert not ReleaseCoverage.open(tmp_path, "c", 80).inherited
