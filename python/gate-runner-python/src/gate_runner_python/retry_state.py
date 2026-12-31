from __future__ import annotations

import pytest

RETRY_PASSED = pytest.StashKey[set[str]]()
RETRY_ERROR = pytest.StashKey[bool]()
RETRY_NOT_JUDGED = pytest.StashKey[set[str]]()
RETRY_UNFINISHED = pytest.StashKey[set[str]]()
RETRY_RECOVERED = pytest.StashKey[set[str]]()
