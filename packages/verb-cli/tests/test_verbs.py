"""A set of verbs becomes one parser: subcommands, positionals, choices, a shared parameter class."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Annotated, Literal, cast

import pytest
from pydantic import Field
from verb_cli import MANY, POSITIONAL, GroupedCli, Invocation, VerbCli, VerbCliError, choice_flags_of, flags_of
from verb_cli.testing import assert_help_tree


@dataclass(frozen=True)
class Target:
    repo: Annotated[str, Field(description="the repository")] = "."
    kb: Annotated[str | None, Field(description="the knowledge base")] = None
    rev: Annotated[str | None, Field(description="a revision")] = None


class Color(enum.Enum):
    RED = "red"
    BLUE = "blue"


def show(target: Target, address: Annotated[str, POSITIONAL], *, mode: Literal["short", "full"] = "short") -> dict[str, object]:
    """Show one thing.

    More text.
    """
    return {"repo": target.repo, "address": address, "mode": mode, "rev": target.rev}


def link(
    target: Target, before: Annotated[str, POSITIONAL], after: Annotated[str | None, POSITIONAL] = None, *words: Annotated[str, POSITIONAL]
) -> tuple:
    """Link things."""
    return (target.kb, before, after, words)


def paint(color: Color = Color.RED, *, count: int = 1) -> tuple[Color, int]:
    """Paint it."""
    return color, count


def pair(a: Annotated[str, POSITIONAL], /, b: str = "x") -> tuple[str, str]:
    """Positional-only."""
    return a, b


def _cli() -> VerbCli:
    return VerbCli({"show": show, "link": link, "paint": paint, "pair": pair}, shared=Target)


def test_a_verb_is_a_subcommand_and_shared_flags_are_folded_into_it() -> None:
    inv = _cli().parse(["show", "doc:a#b", "--repo", "/r", "--rev", "abc"])
    assert inv.name == "show"
    assert inv.call() == {"repo": "/r", "address": "doc:a#b", "mode": "short", "rev": "abc"}
    assert inv.shared == Target(repo="/r", rev="abc")


def _called(inv: Invocation) -> dict[str, str]:
    return cast("dict[str, str]", inv.call())


def test_a_literal_is_a_choice_not_a_json_flag() -> None:
    assert _called(_cli().parse(["show", "x", "--mode", "full"]))["mode"] == "full"
    with pytest.raises(SystemExit):
        _cli().parse(["show", "x", "--mode", "nope"])


def test_optional_and_variadic_positionals_reach_the_call_by_position() -> None:
    assert _cli().parse(["link", "a"]).call() == (None, "a", None, ())
    assert _cli().parse(["link", "a", "b", "w1", "w2", "--kb", "k"]).call() == ("k", "a", "b", ("w1", "w2"))


def test_an_enum_is_a_choice_by_value_and_comes_back_as_the_member() -> None:
    assert _cli().parse(["paint", "--color", "blue", "--count", "2"]).call() == (Color.BLUE, 2)
    assert _cli().parse(["paint"]).call() == (Color.RED, 1)


def test_positional_only_parameters_are_called_by_position() -> None:
    assert _cli().parse(["pair", "q"]).call() == ("q", "x")


def test_the_help_tree_explains_itself() -> None:
    assert_help_tree(_cli().parser(prog="ogy"))


def test_a_verbs_own_specs_exclude_the_shared_parameter() -> None:
    assert [s.dest for s in _cli().specs("show")] == ["address", "mode"]


def test_a_verb_parameter_that_clashes_with_a_shared_one_is_refused() -> None:
    def bad(repo: str = "x") -> None:
        """Bad."""

    with pytest.raises(VerbCliError):
        VerbCli({"bad": bad}, shared=Target)


def test_flags_of_keeps_a_literal_one_json_flag_and_choice_flags_of_makes_choices() -> None:
    assert flags_of(show)[2].needs_json is True
    assert choice_flags_of(show)[2].choices == ("short", "full")


def _grouped() -> GroupedCli:
    def ping() -> str:
        """Ping."""
        return "pong"

    def get(key: str) -> str:
        """Get a key."""
        return key

    def drop(key: str, *, force: bool = False) -> str:
        """Drop a key."""
        return f"{key}{force}"

    return GroupedCli({"ping": (None, ping), "get": ("store", get), "drop": ("store", drop)})


def test_a_grouped_verb_is_group_then_verb_and_a_flat_one_is_alone() -> None:
    cli = _grouped()
    assert cli.names() == ["ping", "get", "drop"]
    assert cli.parse(["ping"]).call() == "pong"
    assert cli.parse(["store", "get", "--key", "a"]).call() == "a"
    assert cli.parse(["store", "drop", "--key", "a", "--force"]).call() == "aTrue"


def test_flags_are_per_group_and_a_missing_group_is_refused() -> None:
    cli = _grouped()
    assert {s.dest for s in cli.groups["store"].specs("drop")} == {"key", "force"}
    with pytest.raises(SystemExit) as caught:
        cli.parse(["get", "--key", "a"])
    assert caught.value.code == 2


def test_a_group_prefix_is_stripped_from_the_verb_name_and_a_collision_is_refused() -> None:
    def project_delete(key: str) -> str:
        """Delete a project."""
        return key

    def delete(key: str) -> str:
        """Delete."""
        return key

    cli = GroupedCli({"project_delete": ("project", project_delete)})
    assert cli.names() == ["delete"]
    assert cli.parse(["project", "delete", "--key", "a"]).call() == "a"
    with pytest.raises(VerbCliError, match="project"):
        GroupedCli({"project_delete": ("project", project_delete), "delete": ("project", delete)})


def test_the_help_is_three_short_levels(capsys: pytest.CaptureFixture[str]) -> None:
    cli = _grouped()
    for argv in ([], ["store"], ["store", "drop"]):
        with pytest.raises(SystemExit):
            cli.parse([*argv, "-h"], prog="app")
    out = capsys.readouterr().out
    root, group, verb = out.split("usage:")[1:]
    assert "store" in root
    assert "get drop" in root
    assert "Get a key" not in root
    assert "-h after its name" in root
    assert "--key Get a key" in group
    assert "--force" in verb


def _pct(
    *, rate: Annotated[str, Field(description="a 95% rate")] = "x", tags: Annotated[list[str] | None, Field(description="labels")] = None
) -> list[str]:
    """Reads ~95% of pages."""
    return [rate, *(tags or [])]


def test_a_percent_sign_in_help_text_does_not_break_help() -> None:
    cli = GroupedCli({"pct": (None, _pct), "pct_other": ("g", _pct)})
    for argv in (["-h"], ["pct", "-h"], ["g", "-h"], ["g", "pct_other", "-h"]):
        with pytest.raises(SystemExit) as stop:
            cli.parse(argv)
        assert stop.value.code == 0


def test_a_list_of_scalars_is_a_repeatable_flag_and_json_still_works() -> None:
    cli = VerbCli({"pct": _pct})
    assert cli.parse(["pct", "--tags", "a", "--tags", "b"]).call() == ["x", "a", "b"]
    assert cli.parse(["pct", "--tags", '["a","b"]']).call() == ["x", "a", "b"]


def test_a_grouped_cli_folds_shared_flags_and_shows_group_descriptions_and_root_texts(capsys: pytest.CaptureFixture[str]) -> None:
    cli = GroupedCli({"show": (None, show), "thing_show": ("thing", show)}, shared=Target, descriptions={"thing": "Things of the repo."})
    assert _called(cli.parse(["thing", "show", "x", "--repo", "/r"]))["repo"] == "/r"
    assert _called(cli.parse(["show", "x", "--rev", "abc"]))["rev"] == "abc"
    parser = cli.parser(prog="app", description="The app.", epilog="More: app group -h.")
    with pytest.raises(SystemExit):
        parser.parse_args(["-h"])
    out = capsys.readouterr().out
    assert "The app." in out
    assert "More: app group -h." in out
    assert "Things of the repo." in out
    assert "Details of a group" not in out


def words(*, find: Annotated[list[str], POSITIONAL], limit: int = 5) -> tuple[list[str], int]:
    """Find by words."""
    return find, limit


def test_a_list_of_scalars_marked_positional_takes_the_words_one_by_one() -> None:
    cli = VerbCli({"words": words})
    assert cli.parse(["words", "a", "b", "--limit", "2"]).call() == (["a", "b"], 2)
    assert cli.parse(["words", "a"]).call() == (["a"], 5)
    with pytest.raises(SystemExit):
        cli.parse(["words"])  # a required list needs at least one word


def review(
    directory: Annotated[str, POSITIONAL] = ".", *, cards: Annotated[list[str] | None, MANY] = None, limit: int = 5
) -> tuple[str, list[str] | None, int]:
    """Review cards."""
    return directory, cards, limit


def test_a_many_option_takes_every_word_after_its_flag_and_may_repeat(capsys: pytest.CaptureFixture[str]) -> None:
    cli = VerbCli({"review": review})
    assert cli.parse(["review", "d", "--cards", "a", "b"]).call() == ("d", ["a", "b"], 5)
    assert cli.parse(["review", "--cards", "a", "--limit", "2", "--cards", "b", "c"]).call() == (".", ["a", "b", "c"], 2)
    assert cli.parse(["review", "--cards=a", "--cards=b"]).call() == (".", ["a", "b"], 5)
    assert cli.parse(["review"]).call() == (".", None, 5)  # left out: the function's own default
    with pytest.raises(SystemExit):
        cli.parse(["review", "--cards"])  # a flag with no word
    with pytest.raises(SystemExit):
        cli.parse(["review", "-h"])
    assert "--cards CARDS [CARDS ...]" in capsys.readouterr().out


def test_a_many_option_that_swallows_a_trailing_positional_is_argparses_own_rule() -> None:
    cli = VerbCli({"review": review})
    assert cli.parse(["review", "--cards", "a", "b"]).call() == (".", ["a", "b"], 5)  # `b` is a card, not the directory


def test_many_marks_only_a_list_of_scalars() -> None:
    def bad(*, cards: Annotated[int, MANY] = 1) -> int:
        return cards

    with pytest.raises(VerbCliError, match="cards"):
        flags_of(bad)


def _quiet() -> int:
    return 0


def test_the_help_of_a_verb_comes_from_docs_when_given() -> None:
    cli = VerbCli({"quiet": _quiet}, docs={"quiet": "Say nothing.\n\nAt length."})
    text = cli.parser(prog="x").format_help()
    assert "Say nothing." in text
    assert "At length." not in text
    grouped = GroupedCli({"quiet": (None, _quiet), "g_quiet": ("g", _quiet)}, docs={"quiet": "Flat.", "g_quiet": "In a group."})
    assert "Flat." in grouped.parser(prog="x").format_help()


@pytest.mark.parametrize("docs", [{}, {"quiet": "a", "other": "b"}])
def test_docs_name_every_verb_and_nothing_else(docs: dict[str, str]) -> None:
    with pytest.raises(VerbCliError):
        VerbCli({"quiet": _quiet}, docs=docs)
    with pytest.raises(VerbCliError):
        GroupedCli({"quiet": (None, _quiet)}, docs=docs)
