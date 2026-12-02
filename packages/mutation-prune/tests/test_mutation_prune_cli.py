"""The CLI maps its flags onto the config, answers --help, refuses a bad flag and an unknown domain before any work."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from mutation_prune.__main__ import build_parser, main

if TYPE_CHECKING:
    from pathlib import Path


def test_an_unknown_domain_is_refused_before_any_run(tmp_path: Path) -> None:
    domains = tmp_path / "d.toml"
    domains.write_text('[domains.orders]\nmodules = ["orders.py"]\n', encoding="utf-8")
    argv = [
        "--domain",
        "nope",
        "--source",
        "src/shop",
        "--domains",
        str(domains),
        "--root",
        str(tmp_path),
        "--state-dir",
        str(tmp_path / "s"),
    ]
    with pytest.raises(KeyError, match="unknown domain 'nope'"):
        main(argv)
    assert not (tmp_path / "s").exists()


def test_the_required_flags_are_domain_source_and_domains() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--domain", "x"])
    flags = ["--domain", "x", "--source", "src/p", "--domains", "d.toml", "--full", "--also-copy", "a", "--also-copy", "b/"]
    got = build_parser().parse_args(flags)
    assert (got.full, got.also_copy, got.tests_dir) == (True, ["a", "b/"], "tests")


def test_help_answers_and_changes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as stop:
        main(["--help"])
    assert stop.value.code == 0
    assert "--domain" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_an_unknown_flag_exits_2() -> None:
    with pytest.raises(SystemExit) as stop:
        main(["--nope"])
    assert stop.value.code == 2
