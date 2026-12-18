"""settings-base is a thin re-export of `layered_config.env`: the same objects, no code of its own."""

from __future__ import annotations

import settings_base
from layered_config import env


def test_every_public_name_is_the_layered_config_one() -> None:
    assert set(settings_base.__all__) == set(env.__all__)
    for name in env.__all__:
        assert getattr(settings_base, name) is getattr(env, name), name
