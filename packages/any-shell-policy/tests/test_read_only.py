from __future__ import annotations

import json
from pathlib import Path

import pytest

from any_shell_policy import read_only_check


@pytest.mark.parametrize(
    "row",
    [
        pytest.param(row, id=row["id"])
        for row in map(json.loads, Path(__file__).with_name("read_only_corpus.jsonl").read_text().splitlines())
    ],
)
def test_real_command_classification(row: dict[str, object]) -> None:
    check = read_only_check(str(row["command"]))
    assert check.kind == row["kind"]
    assert list(check.words) == row["words"]


@pytest.mark.parametrize(
    ("text", "kind", "words"),
    [
        ("time -o timing.txt cat input", "fatal", ()),
        ("time -p -o timing.txt cat input", "fatal", ()),
        ("time -ao timing.txt cat input", "fatal", ()),
        ("time -aotiming.txt cat input", "fatal", ()),
        ("time -fo cat input", "ok", ()),
        ("time --output timing.txt cat input", "fatal", ()),
        ("time -a -o timing.txt cat input", "fatal", ()),
        ("time --output=timing.txt cat input", "fatal", ()),
        ("time -otiming.txt sh -c 'cat input'", "fatal", ()),
        ("env -S 'time -o timing.txt cat input'", "fatal", ()),
        ("nohup cat input", "fatal", ()),
        ("sudo -e cat", "fatal", ()),
        ("sudo --edit cat", "fatal", ()),
        ("time cat input", "ok", ()),
        ("time -p cat input", "ok", ()),
        ("env -C folder cat input", "ok", ()),
        ("nice -n 5 ionice -c 2 cat input", "ok", ()),
        ('rg -n "a>=b" f', "ok", ()),
        ("echo '$(rm x) `rm x`'", "ok", ()),
        ('echo "$(rm x)"', "fatal", ()),
        ('echo "`rm x`"', "fatal", ()),
        ("echo $(echo $(date))", "unclassified", ("date",)),
        ("x=$(cat f)", "ok", ()),
        ("cat $(ls)", "ok", ()),
        ("for f in $(ls); do cat $f; done", "ok", ()),
        ('echo "$(python3 -V)"', "unclassified", ("python3",)),
        ("echo $(cat f > out)", "fatal", ()),
        ("echo $(git reset)", "fatal", ()),
        ("echo $(cat f) >/dev/null", "ok", ()),
        ("echo x;# $(rm x) > out", "ok", ()),
        ("cat <(rm x)", "fatal", ()),
        ("cat >(tee f)", "fatal", ()),
        ("python3 -V; node -v; python3 -V", "unclassified", ("python3", "node")),
        ("python3 -V; rm x", "fatal", ()),
        ("echo 'unterminated", "fatal", ()),
        ("echo $(cat f", "fatal", ()),
        ("sed -n '1466p;854p;12p' f", "ok", ()),
        ("sed -i s/a/b/ f", "fatal", ()),
        ("find . -exec cat {} +", "fatal", ()),
        ("sort --out=result f", "fatal", ()),
        ("rg --pre=cat x", "fatal", ()),
        ("git diff --ext-diff", "fatal", ()),
        ("git branch --list", "ok", ()),
        ("git branch new", "fatal", ()),
        ("git stash list", "ok", ()),
        ("git worktree list", "ok", ()),
        ("IFS=; NAME=value; NAME=value python3 -V", "unclassified", ("python3",)),
        ("inspect() { python3 -V; }", "unclassified", ("python3",)),
        ("function inspect { python3 -V; }", "unclassified", ("python3",)),
        ("*.js; *.ts); python3 -V", "unclassified", ("python3",)),
        ("case x in plain|other) python3 -V;; esac", "unclassified", ("python3",)),
        ('echo ")"; python3 ")"', "unclassified", ("python3",)),
    ],
)
def test_classify_executable_regions(text: str, kind: str, words: tuple[str, ...]) -> None:
    check = read_only_check(text)
    assert check.kind == kind
    assert check.words == words


@pytest.mark.parametrize(
    ("form", "cmd", "kind", "words"),
    [
        ("! {cmd}", "python3 -V", "unclassified", ("python3",)),
        ("time {cmd}", "python3 -V", "unclassified", ("python3",)),
        ("time -p {cmd}", "python3 -V", "unclassified", ("python3",)),
        ("time -- {cmd}", "python3 -V", "unclassified", ("python3",)),
        ("{{ {cmd}; }}", "python3 -V", "unclassified", ("python3",)),
        ("( {cmd} )", "python3 -V", "unclassified", ("python3",)),
        ("! time {{ {cmd}; }}", "python3 -V", "unclassified", ("python3",)),
        ("time -p {{ {cmd}; }}", "python3 -V", "unclassified", ("python3",)),
        ("! time ( {{ {cmd}; }} )", "python3 -V", "unclassified", ("python3",)),
        ("{{ ( ! time -p {{ {cmd}; }} ); }}", "python3 -V", "unclassified", ("python3",)),
        ("if true; then {cmd}; elif false; then echo x; else echo y; fi", "python3 -V", "unclassified", ("python3",)),
        ("until true; do {cmd}; done", "python3 -V", "unclassified", ("python3",)),
        ("for f in a b; do {cmd}; done", "python3 -V", "unclassified", ("python3",)),
        ("select f in a b; do {cmd}; done", "python3 -V", "unclassified", ("python3",)),
        ("{{ ( ! time -p {{ {cmd}; }} ); }}", "cat f", "ok", ()),
        ("{{ ( ! time -p {{ {cmd}; }} ); }}", "rm f", "fatal", ()),
        ("if true; then {cmd}; elif false; then echo x; else echo y; fi", "cat f", "ok", ()),
        ("if true; then {cmd}; elif false; then echo x; else echo y; fi", "rm f", "fatal", ()),
    ],
)
def test_reserved_words_expose_the_grouped_command(form: str, cmd: str, kind: str, words: tuple[str, ...]) -> None:
    check = read_only_check(form.format(cmd=cmd))
    assert (check.kind, check.words) == (kind, words)


@pytest.mark.parametrize(
    "word",
    [
        "!",
    ],
)
def test_quoted_reserved_words_remain_program_names(word: str) -> None:
    check = read_only_check(f"! '{word}'")
    assert (check.kind, check.words) == ("unclassified", (word,))


@pytest.mark.parametrize("header,terminator", [("<<EOF", "EOF"), ("<<'EOF'", "EOF"), ('<<"EOF"', "EOF"), ("<<-EOF", "\tEOF")])
def test_heredoc_body_is_data_and_following_commands_execute(header: str, terminator: str) -> None:
    text = f"cat {header}\n\trm x; > f; $(rm x)\n{terminator}\n"
    assert read_only_check(text).kind == "ok"
    assert read_only_check(text + "rm x").kind == "fatal"
    assert read_only_check(text.replace("cat ", "cat > f ", 1)).kind == "fatal"


def test_nested_case_patterns_are_grammar() -> None:
    text = "case x in a|b) case y in c) cat f;; *) rm x;; esac;; *) echo ok;; esac"
    assert read_only_check(text).kind == "fatal"


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("case x in 'a') rm x;; esac", "fatal"),
        ('case x in "a"|"b") cat f;; "c") rm x;; esac', "fatal"),
        ("case x in a) ;; b) cat f;; esac", "ok"),
        ("case x in a) 'echo' ok;; b) rm x;; esac", "fatal"),
        ("case x in a) ;; b) rm x;; esac", "fatal"),
    ],
)
def test_case_arm_quoting_and_empty_bodies_never_hide_commands(text: str, kind: str) -> None:
    assert read_only_check(text).kind == kind
