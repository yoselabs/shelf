"""`load_profiles` parses a folder once while its files stand, and sees a file that changes (an audit asks for the profiles ~5 times)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.concerns.stacks import profile_data

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

_PROFILE = 'stack = "demo"\nstatus = "{status}"\n'


def test_a_second_load_does_not_parse_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "demo.toml").write_text(_PROFILE.format(status="evidenced"))
    parsed = 0
    real = profile_data.tomllib.loads

    def counting(text: str) -> dict[str, object]:
        nonlocal parsed
        parsed += 1
        return real(text)

    monkeypatch.setattr(profile_data.tomllib, "loads", counting)
    first = profile_data.load_profiles(tmp_path)
    second = profile_data.load_profiles(tmp_path)
    assert first == second
    assert parsed == 1


def test_an_edited_profile_is_read_again_and_a_caller_cannot_poison_the_cache(tmp_path: Path) -> None:
    path = tmp_path / "demo.toml"
    path.write_text(_PROFILE.format(status="evidenced"))
    profile_data.load_profiles(tmp_path).clear()  # a caller emptying its dict leaves the next caller's whole
    assert profile_data.load_profiles(tmp_path)["demo"].status == "evidenced"
    path.write_text(_PROFILE.format(status="provisional-now"))
    assert profile_data.load_profiles(tmp_path)["demo"].status == "provisional-now"
