"""A tiny fixture code base (package `shop`) with one of every clot the report names, built once per run in a temp dir."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

_SHOP = {
    "shop/__init__.py": "",
    # a cycle between two modules of one folder
    "shop/store/__init__.py": "",
    "shop/store/x.py": "from shop.store import y\n",
    "shop/store/y.py": "from shop.store import x\n",
    "shop/services/__init__.py": "",
    # a hub: five sibling units import base (m1..m4 and the report_* group)
    "shop/services/base.py": "",
    "shop/services/m1.py": "from shop.services import base\n",
    "shop/services/m2.py": "from shop.services import base\n",
    "shop/services/m3.py": "from shop.services import base\n",
    "shop/services/m4.py": "from shop.services import base\n",
    # a flat prefix group of three modules; report_b imports report_a (inside the group)
    "shop/services/report_a.py": "from shop.services import base\n",
    "shop/services/report_b.py": "from shop.services import report_a\n",
    "shop/services/report_c.py": "",
    # a mutual pair of sibling units
    "shop/services/ping.py": "from shop.services import pong\n",
    "shop/services/pong.py": "from shop.services import ping\n",
    # a composition root: one module of another layer importing four service units
    "shop/app.py": "from shop.services import m1, m2, m3, m4\n",
}
_TESTS = {
    "tests/test_app.py": "from shop.app import build\n",
    "tests/test_m1.py": "from shop.services import m1\n",
}


@pytest.fixture(scope="session")
def shop_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("shop-code-base")
    for rel, text in {**_SHOP, **_TESTS}.items():
        path = root / "src" / rel if rel.startswith("shop/") else root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root
