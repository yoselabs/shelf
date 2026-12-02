"""One planted-violation pair per finder: a function that must be reported and one that must not."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from any_arch import check, plant

from any_predictable import CODES, rule

if TYPE_CHECKING:
    from pathlib import Path

MOD = "packages/pkg/src/pkg/mod.py"


def _found(tmp_path: Path, source: str, codes: tuple[str, ...] = tuple(CODES)) -> list[str]:
    """The `name#code` of each hit in `source`, sorted."""
    hits = plant(rule(tmp_path, {}, codes=codes), tmp_path, source)
    return sorted(key.removeprefix(f"{MOD}:") for key in hits)


REPORTED = {
    "P1": "def shrink(n: int) -> int:\n    while n > 10:\n        n //= 2\n    return n\n",
    "P2": "def span(lo: int, hi: int) -> int:\n    return hi - lo\n",
    "P3": "def encode_row(x):\n    return x\n\n\ndef decode_row(x):\n    return x\n",
    "P4": "def normalize_name(text: str) -> str:\n    return text.strip().lower()\n",
    "P5": (
        "def parse_pair(text: str) -> tuple[str, str]:\n    if not text:\n        return '', ''\n    if '=' in text:\n"
        "        a, b = text.split('=', 1)\n        return a, b\n    if text.isdigit():\n        return text, text\n    return text, ''\n"
    ),
    "P6": "def merge_runs(items: list[int]) -> list[int]:\n    return sorted(items)\n",
    "P7": "def share(total: int, parts: int) -> int:\n    return total // parts\n",
}
# Each is close to its code but must not be reported.
NOT_REPORTED = {
    "P1": "def twice(n: int) -> int:\n    return n * 2\n",
    "P2": "def total(a: int, name: str) -> int:\n    return a + len(name)\n",
    "P3": "def encode_row(x):\n    return x\n\n\ndef decode_other(x):\n    return x\n",
    "P4": "def normalize_name(text: str) -> int:\n    return len(text)\n",
    "P5": "def parse_pair(text: str) -> tuple[str, str]:\n    return text, text\n",
    "P6": "def merge_runs(items: list[int]) -> str:\n    return str(items)\n",
    "P7": "def share(total: int, parts: int) -> int:\n    return total + parts\n",
}


@pytest.mark.parametrize("code", sorted(REPORTED))
def test_a_planted_function_is_reported(tmp_path: Path, code: str) -> None:
    keys = _found(tmp_path, REPORTED[code], (code,))
    assert keys
    assert all(key.endswith(f"#{code}") for key in keys)


@pytest.mark.parametrize("code", sorted(NOT_REPORTED))
def test_a_near_miss_is_not_reported(tmp_path: Path, code: str) -> None:
    assert _found(tmp_path, NOT_REPORTED[code], (code,)) == []


def test_round_trip_reports_one_side_of_the_pair(tmp_path: Path) -> None:
    assert _found(tmp_path, REPORTED["P3"], ("P3",)) == ["encode_row#P3"]


def test_a_loop_reached_through_a_helper_is_reported_on_the_public_caller(tmp_path: Path) -> None:
    source = "def _spin(n: int) -> int:\n    while n:\n        n -= 1\n    return n\n\n\ndef run(n: int) -> int:\n    return _spin(n)\n"
    assert _found(tmp_path, source, ("P1",)) == ["run#P1"]


@pytest.mark.parametrize(
    "body",
    [
        "    await other()\n",
        "    time.sleep(1)\n",
        "    open('x').read()\n",
        "    random.random()\n",
        "    print('x')\n",
    ],
)
def test_a_function_with_io_await_time_or_randomness_is_skipped(tmp_path: Path, body: str) -> None:
    source = f"async def poll(n: int) -> int:\n    while n:\n{body.replace('    ', '        ')}        n -= 1\n    return n\n"
    assert _found(tmp_path, source) == []
    if "await" not in body:
        assert _found(tmp_path, source.replace("async def", "def")) == []


def test_a_private_function_and_a_method_are_skipped(tmp_path: Path) -> None:
    source = (
        "def _span(lo: int, hi: int) -> int:\n    return hi - lo\n\n\n"
        "class C:\n    def span(self, lo: int, hi: int) -> int:\n        return hi - lo\n"
    )
    assert _found(tmp_path, source) == []


def test_a_polling_loop_with_sleep_stays_excluded(tmp_path: Path) -> None:
    source = "def wait_ready(n: int) -> int:\n    while not ready():\n        sleep(0.1)\n    return n\n"
    assert _found(tmp_path, source) == []


def test_the_scope_is_src_and_a_test_file_is_never_scanned(tmp_path: Path) -> None:
    hits = plant(rule(tmp_path, {}), tmp_path, REPORTED["P2"], "packages/pkg/tests/test_mod.py")
    assert hits == {}


def test_every_code_has_a_hint_naming_the_property() -> None:
    assert sorted(CODES) == ["P1", "P2", "P3", "P4", "P5", "P6", "P7"]
    for spec in CODES.values():
        assert spec.hint.startswith("Property to try")
        assert len(spec.hint.split()) > 8


def test_a_stub_body_is_skipped(tmp_path: Path) -> None:
    source = "def span(lo: int, hi: int) -> int: ...\n\n\ndef span2(lo: int, hi: int) -> int:\n    '''doc'''\n"
    assert _found(tmp_path, source) == []


def test_a_new_uncovered_function_fails_the_check_with_the_hint(tmp_path: Path) -> None:
    module = tmp_path / MOD
    module.parent.mkdir(parents=True)
    module.write_text(REPORTED["P2"], encoding="utf-8")
    with pytest.raises(AssertionError) as failure:
        check(rule(tmp_path, {}), tmp_path)
    text = str(failure.value)
    assert f"new: {MOD}:span#P2" in text
    assert "P1, the function reaches a while loop" in text
    assert "HARD kill timeout" in text
    assert "hypothesis.given" in text
