"""The contexts run measures a project it knows nothing about, from the parameters alone."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

import pytest

from mutation_prune import Domains, PruneConfig
from mutation_prune.config import Workspace
from mutation_prune.contexts import contexts

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "lib" / "shop").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "lib" / "shop" / "__init__.py").write_text("")
    (root / "lib" / "shop" / "orders.py").write_text(
        "def total(a, b):\n    return a + b\n\n\ndef unused():\n    return 0\n", encoding="utf-8"
    )
    (root / "tests" / "test_orders.py").write_text(
        "import sys\nsys.path.insert(0, 'lib')\nfrom shop.orders import total\n\ndef test_total():\n    assert total(1, 2) == 3\n"
    )
    (root / "pyproject.toml").write_text("[tool.pytest.ini_options]\npythonpath = ['lib']\n")
    return root


def config(project: Path, tmp_path: Path) -> PruneConfig:
    return PruneConfig(
        root=project,
        source="lib/shop",
        domains=Domains({"orders": ("orders.py",)}),
        state_dir=tmp_path / "state",
        env={"PATH": os.environ["PATH"]},
        workers=1,
    )


def test_each_test_gets_the_lines_it_ran_under_the_source_parameter(project: Path, tmp_path: Path) -> None:
    cfg = config(project, tmp_path)
    by, passed = contexts(cfg, Workspace(cfg.state_dir, "orders"))
    assert set(passed) == {"tests/test_orders.py::test_total"}
    reached = by["tests/test_orders.py::test_total"]
    assert ("lib/shop/orders.py", 2) in reached
    assert ("lib/shop/orders.py", 6) not in reached  # `unused` never ran


def test_a_repeat_is_served_from_the_cache_until_the_tests_change(project: Path, tmp_path: Path) -> None:
    cfg = config(project, tmp_path)
    ws = Workspace(cfg.state_dir, "orders")
    contexts(cfg, ws)
    marker = ws.ctx / "ctx.json"
    marker.write_text(json.dumps({"tests/test_orders.py::test_total": [["lib/shop/orders.py", 99]]}))
    by, _ = contexts(cfg, ws)
    assert by["tests/test_orders.py::test_total"] == {("lib/shop/orders.py", 99)}
    (project / "tests" / "test_orders.py").write_text((project / "tests" / "test_orders.py").read_text() + "\n# edited\n")
    by, _ = contexts(cfg, ws)
    assert ("lib/shop/orders.py", 2) in by["tests/test_orders.py::test_total"]
