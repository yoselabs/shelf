from __future__ import annotations

import pytest

from any_ticket_loop.testing_rig import Rig, make_rig


@pytest.fixture
def rig() -> Rig:
    return make_rig()
