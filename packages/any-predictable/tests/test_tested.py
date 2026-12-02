"""A function counts as tested only by a test that Hypothesis's `given` decorates; pytest-bdd's `given` shares the name and does not."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from any_arch import plant

from any_predictable import rule

if TYPE_CHECKING:
    from pathlib import Path

SOURCE = "def span(lo: int, hi: int) -> int:\n    return hi - lo\n"
KEY = "packages/pkg/src/pkg/mod.py:span#P2"
TEST_PATH = "packages/pkg/tests/test_span.py"


def _reported(tmp_path: Path, test: str, test_path: str = TEST_PATH) -> bool:
    tests = tmp_path / test_path
    tests.parent.mkdir(parents=True, exist_ok=True)
    tests.write_text(test, encoding="utf-8")
    return KEY in plant(rule(tmp_path, {}), tmp_path, SOURCE)


@pytest.mark.parametrize(
    "test",
    [
        "from hypothesis import given\nfrom pkg.mod import span\n\n\n@given(1)\ndef test_a(x):\n    span(x, 1)\n",
        "from hypothesis import given as g\nfrom pkg.mod import span\n\n\n@g(1)\ndef test_a(x):\n    span(x, 1)\n",
        "import hypothesis as h\nfrom pkg.mod import span\n\n\n@h.given(1)\ndef test_a(x):\n    span(x, 1)\n",
        "import hypothesis\nfrom pkg import mod\n\n\n@hypothesis.given(1)\ndef test_a(x):\n    mod.span(x, 1)\n",
        (
            "import hypothesis.strategies as st\nimport hypothesis\nfrom pkg import mod\n\n\n"
            "@hypothesis.given(st.integers())\ndef test_a(x):\n    mod.span(x, 1)\n"
        ),
        (
            "from hypothesis import given, settings\nfrom pkg.mod import span\n\n\n"
            "@settings(max_examples=3)\n@given(1)\ndef test_a(x):\n    span(x, 1)\n"
        ),
        "from hypothesis import given\nfrom pkg.mod import span\n\n\n@given(span)\ndef test_a(x):\n    pass\n",
    ],
)
def test_a_hypothesis_given_in_the_package_tests_covers_the_function(tmp_path: Path, test: str) -> None:
    assert not _reported(tmp_path, test)


@pytest.mark.parametrize(
    "test",
    [
        # pytest-bdd's given: the word, not the library
        "from pytest_bdd import given\nfrom pkg.mod import span\n\n\n@given('a span')\ndef _a():\n    span(1, 2)\n",
        "import pytest_bdd as bdd\nfrom pkg.mod import span\n\n\n@bdd.given('a span')\ndef _a():\n    span(1, 2)\n",
        # the later import wins: given is pytest-bdd's by the time it decorates
        (
            "from hypothesis import given\nfrom pytest_bdd import given\nfrom pkg.mod import span\n\n\n"
            "@given('a')\ndef _a():\n    span(1, 2)\n"
        ),
        # a given name that was never imported
        "from pkg.mod import span\n\n\n@given('a')\ndef _a():\n    span(1, 2)\n",
        # hypothesis imported, but the function is called by an example test
        "from hypothesis import given\nfrom pkg.mod import span\n\n\ndef test_a():\n    assert span(1, 2) == 1\n",
        # a property test that tests something else
        "from hypothesis import given\nfrom pkg.mod import other\n\n\n@given(1)\ndef test_a(x):\n    other(x)\n",
    ],
)
def test_pytest_bdd_given_an_example_test_or_an_unrelated_property_does_not_cover_it(tmp_path: Path, test: str) -> None:
    assert _reported(tmp_path, test)


def test_a_hypothesis_test_of_another_package_does_not_cover_it(tmp_path: Path) -> None:
    test = "from hypothesis import given\nfrom pkg.mod import span\n\n\n@given(1)\ndef test_a(x):\n    span(x, 1)\n"
    assert _reported(tmp_path, test, "packages/other/tests/test_span.py")


def test_a_hypothesis_test_among_bdd_steps_in_one_file_covers_only_what_it_names(tmp_path: Path) -> None:
    test = (
        "from hypothesis import given\nfrom pytest_bdd import given as step\nfrom pkg.mod import span\n\n\n"
        "@step('a')\ndef _a():\n    span(1, 2)\n\n\n@given(1)\ndef test_b(x):\n    x + 1\n"
    )
    assert _reported(tmp_path, test)
