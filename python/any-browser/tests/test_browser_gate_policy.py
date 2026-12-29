from __future__ import annotations

import pytest

from .test_browser_smoke import browser_unavailable_policy


def test_skips_when_browser_not_required() -> None:
    with pytest.raises(pytest.skip.Exception):
        browser_unavailable_policy("no chromium on this dev machine", required=False)


def test_fails_when_browser_required() -> None:
    with pytest.raises(pytest.fail.Exception):
        browser_unavailable_policy("engine did not launch", required=True)
