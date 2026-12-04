"""Layered config over a small model: precedence, provenance per key, the closed refusal reasons, `~` against the given home."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict, Field

from layered_config import ConfigLayers, HomePath, Loaded, Refused, RelativePathError, Source

HOME = Path("/home/someone")


class Reason(StrEnum):
    TOML = "toml"
    UNKNOWN_KEY = "unknown_key"
    TYPE = "type"
    RELATIVE_PATH = "relative_path"
    COUNT = "count"
    MISSING = "missing"


class Binding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    checkout: HomePath | None = None
    label: str | None = None


class Machine(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    db: HomePath = HOME / "state/f.db"
    slot_count: int = Field(default=1, ge=1, strict=True)
    name: str = "x"
    backlogs: dict[str, Binding] = {}


LAYERS = ConfigLayers(
    Machine,
    toml=Reason.TOML,
    default=Reason.TYPE,
    by_error={
        "extra_forbidden": Reason.UNKNOWN_KEY,
        RelativePathError: Reason.RELATIVE_PATH,
        "greater_than_equal": Reason.COUNT,
        "missing": Reason.MISSING,
    },
)


def loaded(text: str | None, flags: dict[str, object] | None = None) -> Loaded[Machine]:
    found = LAYERS.load(text, flags, HOME)
    assert isinstance(found, Loaded), found
    return found


def refused(text: str | None, flags: dict[str, object] | None = None) -> Refused[Reason]:
    found = LAYERS.load(text, flags, HOME)
    assert isinstance(found, Refused), found
    return found


def test_no_file_and_no_flags_is_every_default() -> None:
    found = loaded(None)
    assert found.value == Machine()
    assert found.source_of("db") is Source.DEFAULT
    assert found.sources == {}


def test_flag_beats_file_beats_default_per_key() -> None:
    text = 'db = "/file/f.db"\nslot_count = 2\n'
    found = loaded(text, {"slot_count": 3, "name": None})
    assert found.value.slot_count == 3
    assert found.value.db == Path("/file/f.db")
    assert [found.source_of(key) for key in ("slot_count", "db", "name")] == [Source.FLAG, Source.FILE, Source.DEFAULT]


def test_provenance_is_per_dotted_key_for_nested_tables() -> None:
    found = loaded('[backlogs.work]\ncheckout = "~/w"\n', {"backlogs.work.label": "ok"})
    assert found.value.backlogs["work"] == Binding(checkout=HOME / "w", label="ok")
    assert found.source_of("backlogs.work.checkout") is Source.FILE
    assert found.source_of("backlogs.work.label") is Source.FLAG


def test_unknown_top_level_key_has_no_source() -> None:
    with pytest.raises(KeyError):
        loaded(None).source_of("sandbox")


def test_tilde_expands_against_the_given_home_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", "/elsewhere")
    found = loaded('db = "~/state/f.db"', {"backlogs": {"a": {"checkout": "~"}}})
    assert found.value.db == HOME / "state/f.db"
    assert found.value.backlogs["a"].checkout == HOME


@pytest.mark.parametrize(
    "text, flags, reason, key",
    [
        ("db = ", None, Reason.TOML, ""),
        ("[db\n", None, Reason.TOML, ""),
        ('sandbox = "x"\n', None, Reason.UNKNOWN_KEY, "sandbox"),
        ("[model]\nname = 'x'\n", None, Reason.UNKNOWN_KEY, "model"),
        ("[backlogs.a]\nbogus = 1\n", None, Reason.UNKNOWN_KEY, "backlogs.a.bogus"),
        ("db = 1", None, Reason.TYPE, "db"),
        ("slot_count = true", None, Reason.TYPE, "slot_count"),
        ('slot_count = "2"', None, Reason.TYPE, "slot_count"),
        ('db = "relative/f.db"', None, Reason.RELATIVE_PATH, "db"),
        ("slot_count = 0", None, Reason.COUNT, "slot_count"),
        (None, {"db": "rel"}, Reason.RELATIVE_PATH, "db"),
        (None, {"slot_count": 0}, Reason.COUNT, "slot_count"),
    ],
)
def test_the_first_error_is_a_closed_reason_with_its_key(
    text: str | None, flags: dict[str, object] | None, reason: Reason, key: str
) -> None:
    found = refused(text, flags)
    assert (found.reason, found.key) == (reason, key)
    assert found.detail


def test_every_given_value_is_checked_even_when_a_flag_overrides_it() -> None:
    assert refused("slot_count = 0", {"slot_count": 2}).reason is Reason.COUNT


def test_an_unmapped_error_type_takes_the_default_reason() -> None:
    assert refused("name = 5").reason is Reason.TYPE


def test_a_required_field_the_file_omits_is_refused_only_in_the_merged_model() -> None:
    class Needs(BaseModel):
        model_config = ConfigDict(extra="forbid")
        token: str

    layers = ConfigLayers(Needs, toml=Reason.TOML, default=Reason.TYPE, by_error={"missing": Reason.MISSING})
    assert layers.load("", None) == Refused(Reason.MISSING, "token", "Field required")
    found = layers.load("", {"token": "t"})
    assert isinstance(found, Loaded)
    assert found.source_of("token") is Source.FLAG
