"""The spellings an agent takes from a tool call become the flags they stand for."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

import pytest
import verb_cli as vc
from hypothesis import given, settings
from hypothesis import strategies as st
from verb_cli import POSITIONAL, FlagJsonError, GroupedCli, VerbCli, flags_of
from verb_cli.lenient import Lenient, forgive, lenient_kwargs_of, rewrite


def find(
    *, ref: str | None = None, text: str | None = None, tag: list[str] | None = None, fresh: bool = False, kind: str | int | None = None
) -> dict[str, object]:
    """Find."""
    return {"ref": ref, "text": text, "tag": tag, "fresh": fresh, "kind": kind}


SPECS = flags_of(find)
CASES = [
    ("name=value", ["ref=x"], ["--ref=x"]),
    ("switch false", ["fresh=false"], ["--no-fresh"]),
    ("switch true", ["--fresh=yes"], ["--fresh"]),
    ("words become repeated items", ["--tag", "a,b"], ["--tag=a", "--tag=b"]),
    ("a lone bare word goes to first", ["slow"], ["--ref=slow"]),
    ("a given flag keeps the bare word bare", ["--ref=y", "slow"], ["--ref=y", "slow"]),
    ("a value that starts with a dash", ["text=-when"], ["--text=-when"]),
]


@pytest.mark.parametrize(("words", "flags"), [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_a_spelling_becomes_the_flag_it_stands_for(words: list[str], flags: list[str]) -> None:
    assert forgive(words, SPECS, first="--ref") == flags


def test_a_literal_parameter_keeps_its_commas_as_text() -> None:
    assert forgive(["tag=a,b"], SPECS, literal=["tag"]) == ["--tag=a,b"]


def test_a_bare_word_for_a_json_flag_is_taken_as_the_string() -> None:
    cli = VerbCli({"find": find})
    ns = cli.parser().parse_args(["find", "--kind", "observation"])
    assert lenient_kwargs_of(ns, cli.specs("find"))["kind"] == "observation"
    ns = cli.parser().parse_args(["find", "--kind", "42"])
    assert lenient_kwargs_of(ns, cli.specs("find"))["kind"] == 42


def test_a_grouped_cli_parses_with_the_forgiving_reader() -> None:
    cli = GroupedCli({"find": (None, find), "x_find": ("x", find)})
    assert cli.parse(["find", "slow"], lenient=Lenient(first="--ref")).call()["ref"] == "slow"
    assert cli.parse(["x", "find", "ref=a", "fresh=true"], lenient=Lenient(first="--ref")).call() == {
        "ref": "a",
        "text": None,
        "tag": None,
        "fresh": True,
        "kind": None,
    }


def test_a_bare_word_for_a_dict_flag_is_still_an_error() -> None:
    def tagged(*, meta: dict[str, str] | None = None) -> None:
        """Tagged."""

    cli = VerbCli({"tagged": tagged})
    ns = cli.parser().parse_args(["tagged", "--meta", "hello"])
    with pytest.raises(FlagJsonError):
        lenient_kwargs_of(ns, cli.specs("tagged"))


def test_the_app_names_its_own_refusal_for_a_word_that_is_not_json_for_a_dict_flag() -> None:
    class WordRefusedError(Exception):
        pass

    def tagged(*, meta: dict[str, str] | None = None) -> None:
        """Tagged."""

    def refuse(spec: vc.FlagSpec, text: str) -> Exception | None:
        return WordRefusedError(f"{spec.flag} takes an object, not {text!r}")

    cli = VerbCli({"tagged": tagged})
    ns = cli.parser().parse_args(["tagged", "--meta", "hello"])
    with pytest.raises(WordRefusedError, match="--meta takes an object"):
        lenient_kwargs_of(ns, cli.specs("tagged"), Lenient(refuse=refuse))
    ok = cli.parser().parse_args(["tagged", "--meta", '{"a": "b"}'])
    assert lenient_kwargs_of(ok, cli.specs("tagged"), Lenient(refuse=refuse)) == {"meta": {"a": "b"}}
    declined = Lenient(refuse=lambda _spec, _text: None)
    with pytest.raises(FlagJsonError):
        lenient_kwargs_of(cli.parser().parse_args(["tagged", "--meta", "hello"]), cli.specs("tagged"), declined)


def test_a_number_for_a_str_or_list_flag_stays_the_word() -> None:
    def pick(*, version: str | list[str] | None = None) -> None:
        """Pick."""

    cli = VerbCli({"pick": pick})
    for word in ("2024", "true"):
        ns = cli.parser().parse_args(["pick", "--version", word])
        assert lenient_kwargs_of(ns, cli.specs("pick"))["version"] == word


def test_a_repeatable_item_that_starts_with_a_bracket_is_the_item_and_json_items_are_converted() -> None:
    def put(*, tag: list[str] | None = None, size: list[int] | None = None) -> None:
        """Put."""

    cli = VerbCli({"put": put})
    ns = cli.parser().parse_args(["put", "--tag", "[wip] x", "--size", "[1, 2]"])
    kwargs = vc.kwargs_of(ns, cli.specs("put"))
    assert kwargs == {"tag": ["[wip] x"], "size": [1, 2]}


def test_a_flag_followed_by_a_flag_gets_no_value_so_argparse_says_so() -> None:
    assert forgive(["--text", "--ref", "x"], SPECS) == ["--text", "--ref=x"]


def test_a_positional_is_not_spelled_as_a_flag() -> None:
    def read(ref: Annotated[str, POSITIONAL]) -> None:
        """Read."""

    specs = flags_of(read)
    assert forgive(["ref=abc"], specs, first="--ref") == ["ref=abc"]


def test_shared_flags_are_hoisted_before_a_double_dash() -> None:
    @dataclass(frozen=True)
    class Shared:
        repo: str = "."

    def show(*words: str) -> None:
        """Show."""

    cli = GroupedCli({"show": (None, show)}, shared=Shared)
    assert cli._hoisted(["--repo", "/r", "show", "--", "-x"]) == ["show", "--repo", "/r", "--", "-x"]


@settings(derandomize=True, max_examples=200)
@given(st.lists(st.text(max_size=12), max_size=6))
def test_forgive_and_rewrite_answer_a_list_of_words_for_any_words(words: list[str]) -> None:
    for out in (forgive(words, SPECS, first="--ref"), rewrite(words, SPECS, Lenient(first="--ref"))):
        assert all(isinstance(word, str) for word in out)
        assert len(out) >= len([w for w in words if not w.startswith("-") and "=" not in w]) - 1


def _spec(flag: str, *, required: bool = False) -> vc.FlagSpec:
    return vc.FlagSpec(dest=flag.removeprefix("--"), flag=flag, base=str, needs_json=False, required=required, default=None, help="x")


def test_a_bare_word_goes_to_the_first_flag_the_verb_has_unless_it_asks_for_another() -> None:
    first = ("--ref", "--text")
    assert forgive(["w"], [_spec("--text")], first=first) == ["--text=w"]
    assert forgive(["w"], [_spec("--ref", required=True), _spec("--text")], first=first) == ["--ref=w"]
    assert forgive(["w"], [_spec("--text"), _spec("--limit", required=True)], first=first) == ["w"]
    assert forgive(["w"], [_spec("--note")], first=first) == ["w"]


@dataclass
class _Home:
    home: str = "."


def test_a_shared_flag_and_its_value_are_not_bare_words_to_a_lenient_parse() -> None:
    def show(what: str = "w") -> str:
        return what

    cli = GroupedCli({"show": ("g", show)}, shared=_Home)
    call = cli.parse(["g", "show", "what=x", "--home", "/h"], lenient=Lenient(first="--what"))
    assert (call.kwargs, call.shared) == ({"what": "x"}, _Home(home="/h"))
