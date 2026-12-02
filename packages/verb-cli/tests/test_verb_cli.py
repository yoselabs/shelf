"""A signature becomes flags (moved from a2kay tests/test_cli_verbs.py, the flag machinery)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Annotated, Literal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import BaseModel, Field
from verb_cli import FlagJsonError, FlagSpec, VerbCliError, choice_flags_of, flags_of, kwargs_of, spec_from_json, spec_to_json, to_argparse


class _Where(BaseModel):
    field: str
    value: int


class _Router:
    async def read(
        self,
        type_: Annotated[str, Field(alias="type", description="the kind")],
        id_: Annotated[str, Field(alias="id")],
        *args: str,
        where: _Where | None = None,
        **kwargs: str,
    ) -> None: ...


def _parse(fn: object, argv: list[str]) -> dict[str, object]:
    parser = argparse.ArgumentParser(exit_on_error=False)
    specs = flags_of(fn)  # type: ignore[arg-type]
    to_argparse(parser, specs)
    return kwargs_of(parser.parse_args(argv), specs)


def test_the_alias_names_the_flag_and_the_description_is_the_help() -> None:
    specs = flags_of(_Router().read)
    assert [(s.dest, s.flag, s.required, s.help) for s in specs] == [
        ("type_", "--type", True, "the kind"),
        ("id_", "--id", True, "text"),
        ("where", "--where", False, 'JSON object {"field": …, "value": …}'),
    ]


def test_a_model_flag_is_json_validated_into_the_model() -> None:
    kwargs = _parse(_Router().read, ["--type", "project", "--id", "p1", "--where", '{"field": "n", "value": 3}'])
    assert kwargs == {"type_": "project", "id_": "p1", "where": _Where(field="n", value=3)}


def test_bool_param_becomes_a_paired_flag() -> None:
    async def sample(*, dry_run: bool = False) -> None: ...

    assert _parse(sample, ["--dry-run"]) == {"dry_run": True}
    assert _parse(sample, ["--no-dry-run"]) == {"dry_run": False}
    assert _parse(sample, []) == {"dry_run": False}  # signature default


def test_container_param_is_one_json_flag() -> None:
    async def sample(*, frontmatter: dict | None = None, tags: list[str] | None = None) -> None: ...

    assert _parse(sample, ["--frontmatter", '{"a":1}', "--tags", '["x"]']) == {"frontmatter": {"a": 1}, "tags": ["x"]}


def test_int_path_and_optional_flags() -> None:
    async def sample(*, limit: int = 8, ratio: float = 0.5, root: Path | None = None, cursor: str | None = None) -> None: ...

    kwargs = _parse(sample, ["--limit", "20", "--ratio", "0.25", "--root", "a/b"])
    assert kwargs == {"limit": 20, "ratio": 0.25, "root": Path("a/b"), "cursor": None}


def test_a_json_flag_left_out_keeps_its_default() -> None:
    async def sample(*, bound: Literal["wire", "store"] = "wire") -> None: ...

    assert _parse(sample, []) == {}
    assert _parse(sample, ["--bound", '"store"']) == {"bound": "store"}


def test_a_missing_required_flag_is_a_usage_error() -> None:
    async def sample(name: str) -> None: ...

    assert flags_of(sample)[0].required
    # The rejection is the stdlib's: CPython 3.12.3 exits even under exit_on_error=False, later patches raise.
    with pytest.raises((argparse.ArgumentError, SystemExit)):
        _parse(sample, [])


def test_invalid_json_names_the_flag() -> None:
    async def sample(*, frontmatter_extra: Annotated[dict | None, Field(alias="fm")] = None) -> None: ...

    with pytest.raises(FlagJsonError) as caught:
        _parse(sample, ["--fm", "{nope"])
    assert caught.value.flag == "--fm"
    assert caught.value.value == "{nope"
    assert str(caught.value).startswith("--fm: invalid JSON (")
    assert isinstance(caught.value, VerbCliError)


def test_an_unannotated_parameter_is_text() -> None:
    def sample(name, count=1):  # type: ignore[no-untyped-def]
        ...

    assert _parse(sample, ["--name", "x"]) == {"name": "x", "count": 1}


class _Doc(BaseModel):
    a: int


def _typed(  # noqa: PLR0917
    name: str,
    count: int,
    ratio: float,
    where: Path,
    flag: bool,
    doc: _Doc,
    items: list[str],
    mode: Literal["a", "b"],
    *,
    note: Annotated[str, Field(description="given")] = "",
) -> None: ...


def test_a_param_without_a_description_shows_its_type_label() -> None:
    helps = {s.dest: s.help for s in flags_of(_typed)}
    assert helps == {
        "name": "text",
        "count": "integer",
        "ratio": "number",
        "where": "path",
        "flag": "true or false",
        "doc": 'JSON object {"a": …}',
        "items": "JSON array",
        "mode": "JSON value",
        "note": "given",
    }


def test_every_flag_of_a_parser_has_help_text() -> None:
    parser = argparse.ArgumentParser()
    to_argparse(parser, flags_of(_typed))
    assert all(a.help for a in parser._actions if a.dest != "help")


class Level(BaseModel):
    level: str
    reason: str


def test_a_model_flag_without_a_description_names_its_keys() -> None:
    async def fn(*, sensitive: Level | None = None) -> None: ...

    (spec,) = flags_of(fn)
    assert spec.help == 'JSON object {"level": …, "reason": …}'


async def _every_kind(
    *,
    ref: str,
    n: int = 3,
    ratio: float = 0.5,
    where: Path | None = None,
    on: bool = False,
    mode: Literal["a", "b"] = "a",
    tags: list[str] | None = None,
    doc: dict[str, int] | None = None,
    kind: str | list[str] | None = None,
) -> None: ...


def test_a_spec_survives_a_round_trip_through_json_and_still_makes_the_same_flag() -> None:
    from verb_cli.lenient import lenient_kwargs_of  # noqa: PLC0415

    specs = choice_flags_of(_every_kind)
    back = [spec_from_json(json.loads(json.dumps(spec_to_json(s)))) for s in specs]
    argv = ["--ref", "r", "--n", "4", "--mode", "b", "--tags", "x", "--tags", "y", "--doc", '{"a": 1}', "--kind", "word", "--on"]

    def parsed(items: list[FlagSpec]) -> dict[str, object]:
        parser = argparse.ArgumentParser()
        to_argparse(parser, items)
        return lenient_kwargs_of(parser.parse_args(argv), items)

    assert parsed(back) == parsed(specs)
    assert parsed(back)["kind"] == "word"


@given(st.sampled_from(choice_flags_of(_every_kind)))
def test_a_spec_written_read_and_written_again_is_the_same_json(spec: FlagSpec) -> None:
    """``base`` (the python type) is not kept; what a parser needs is, so the wire form is the fixed point."""
    written = spec_to_json(spec)
    assert spec_to_json(spec_from_json(json.loads(json.dumps(written)))) == written
