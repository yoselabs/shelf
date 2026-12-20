"""The imports of a module a renamed shelf package moved: which sites the engine moves exactly, which it only names (shelf-nbmm.196)."""

from __future__ import annotations

import pytest
from blueprint import import_moves

OLD, NEW = "settings_base", "layered_config.env"


def _moved(text: str) -> str:
    return import_moves.rewrite(text, import_moves.find(text, OLD, NEW))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("from settings_base import A, B\n", "from layered_config.env import A, B\n"),
        ("from settings_base import (\n    A,  # keep\n    B,\n)\n", "from layered_config.env import (\n    A,  # keep\n    B,\n)\n"),
        ("import settings_base\nx = settings_base.A\n", "import layered_config.env as settings_base\nx = settings_base.A\n"),
        ("import settings_base as sb\n", "import layered_config.env as sb\n"),
        (
            "def f():\n    from settings_base import A  # lazy\n    return A\n",
            "def f():\n    from layered_config.env import A  # lazy\n    return A\n",
        ),
        ("if TYPE_CHECKING:\n    from settings_base import A\n", "if TYPE_CHECKING:\n    from layered_config.env import A\n"),
        ("s = 'é'; from settings_base import A\n", "s = 'é'; from layered_config.env import A\n"),
        ("from settings_base import A\r\nfrom other import B\r\n", "from layered_config.env import A\r\nfrom other import B\r\n"),
    ],
    ids=["from", "from-parenthesized", "bare-import", "aliased-import", "function-level", "type-checking", "after-non-ascii", "crlf"],
)
def test_an_import_of_exactly_the_old_module_moves_by_its_module_name_alone(text: str, expected: str) -> None:
    sites = import_moves.find(text, OLD, NEW)
    assert sites
    assert all(site.mechanical for site in sites)
    assert _moved(text) == expected


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("from settings_base.sub import A\n", "submodule"),
        ("import settings_base.sub\n", "submodule"),
        ("import os, settings_base\n", "several modules"),
        ("from \\\n    settings_base import A\n", "split over lines"),
        ('m = importlib.import_module("settings_base")\n', "a string names the old module"),
        ('patch("settings_base.config.load")\n', "a string names the old module"),
        ("from settings_base import (\n", "does not parse"),
    ],
    ids=["from-submodule", "import-submodule", "several-modules", "split", "dynamic-import", "patch-target", "unparseable"],
)
def test_a_site_the_map_cannot_prove_is_named_with_why_and_never_edited(text: str, why: str) -> None:
    sites = import_moves.find(text, OLD, NEW)
    assert sites
    assert not any(site.mechanical for site in sites)
    assert why in sites[0].why
    assert _moved(text) == text


@pytest.mark.parametrize(
    "text",
    [
        "from other import settings_base_x\n",
        "import settings_basement\n",
        "from .settings_base import A\n",
        "x = 'settings_base is a name'\n",
        "# from settings_base import A\n",
    ],
    ids=["longer-name", "longer-module", "relative", "prose-string", "comment"],
)
def test_a_name_that_is_not_the_old_module_is_no_site(text: str) -> None:
    assert import_moves.find(text, OLD, NEW) == ()


def test_sites_come_in_line_order_with_the_exact_replacement_shown() -> None:
    sites = import_moves.find("import os\nimport settings_base\nfrom settings_base import A\n", OLD, NEW)
    assert [(s.line, s.before, s.after) for s in sites] == [
        (2, "import settings_base", "import layered_config.env as settings_base"),
        (3, "from settings_base import", "from layered_config.env import"),
    ]
