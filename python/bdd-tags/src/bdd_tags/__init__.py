from __future__ import annotations

from typing import TYPE_CHECKING, Final

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

TRACE_PREFIXES: Final = ("spec:", "bug:")
KNOWN_BUG: Final = "known_bug:"
PENDING: Final = "pending"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", f"{PENDING}: a scenario whose steps are not written yet; reported as skipped (bdd-tags)")


@pytest.hookimpl(tryfirst=True)
def pytest_bdd_apply_tag(tag: str, function: Callable[..., object]) -> bool | None:
    if tag.startswith(TRACE_PREFIXES):
        return True
    if tag.startswith(KNOWN_BUG):
        pytest.mark.xfail(reason=f"{tag}: not fixed yet", strict=True)(function)
        return True
    return None


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if item.get_closest_marker(PENDING) is not None:
            item.add_marker(pytest.mark.skip(reason="pending: steps not implemented"))


__all__ = ["KNOWN_BUG", "PENDING", "TRACE_PREFIXES", "pytest_bdd_apply_tag", "pytest_collection_modifyitems", "pytest_configure"]
