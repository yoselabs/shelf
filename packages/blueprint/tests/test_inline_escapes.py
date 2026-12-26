from __future__ import annotations

import contextlib
import subprocess
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint import escape_ledger, escape_scan, floor
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.tools import comments as escape_comments
from blueprint.tools import silencers as escape_rules
from hypothesis import given, settings
from hypothesis import strategies as st

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ID = "stack.inline-escapes"
_TODAY = date(2026, 12, 25)
_STATE = ".config/blueprint.toml"
_NOQA = "x = 1  # noqa: S608\n"
_LEAK = "gitleaks@allow".replace("@", ":")
_SPELL = "codespell@ignore".replace("@", ":")


def _row(repo: Repo):
    return next(r for r in run(repo.root, env=repo.env, today=_TODAY).rows if r.id == _ID)


def _lock(repo: Repo) -> tuple[int, str]:
    code, lines = escape_ledger.command(repo.root, _TODAY, lock_it=True)
    return code, "\n".join(lines)


def _based(repo: Repo, files: dict[str, str]) -> None:
    for path, text in files.items():
        repo.write(path, text)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("checkout", "-q", "-b", "work")


def _approval(rule: str, file: str, count: int, extra: str = 'decided_by = "owner"\nconfirmed_on = 2026-12-20\n') -> str:
    return f'[[approval]]\nrule = "{rule}"\nfile = "{file}"\ncount = {count}\nreason = "agreed"\n{extra}'


@pytest.mark.parametrize(
    ("path", "text", "rules"),
    [
        ("a.py", "x = 1  # noqa\n", ["noqa"]),
        ("a.py", "x = (  \n    1#noqa\n", ["noqa"]),
        ("a.py", "x = 1  #NOQA:E501,S608\n", ["noqa:E501", "noqa:S608"]),
        ("a.py", "x = 1  # noqa F401\n", ["noqa"]),
        ("a.py", "x = 1  # why # noqa : F401\n", ["noqa:F401"]),
        ("a.py", "# ruff: noqa\n", ["file-noqa"]),
        ("a.py", "# flake8: noqa\n", ["file-noqa"]),
        ("a.py", "# flake8:noqa:F401\n", ["file-noqa:F401"]),
        ("a.py", "x = 1  # ruff: ignore[F401, E501]\n", ["ruff-ignore:E501", "ruff-ignore:F401"]),
        ("a.py", "# ruff: file-ignore[F401]\n", ["ruff-file-ignore:F401"]),
        ("a.py", "# ruff: disable[F401]\nimport os\n# ruff: enable[F401]\n", ["ruff-disable:F401"]),
        ("a.py", "x = 1  # type:ignore[a,b]\n", ["type-ignore:a", "type-ignore:b"]),
        ("a.py", "# type: ignore\nx = 1\n", ["file-type-ignore"]),
        ("a.py", "x = 1  # pyrefly: ignore[bad-return]\n", ["pyrefly-ignore:bad-return"]),
        ("a.py", "# pyrefly: ignore-errors\n", ["pyrefly-ignore-errors"]),
        ("a.py", "x = 1  # pyright: ignore\n", ["pyright-ignore"]),
        ("a.py", "# pyright: basic\n", ["pyright-config"]),
        ("a.py", "x = 1  # ty: ignore\ny = 2  # zuban: ignore\nz = 3  # pyre-fixme\n", ["pyre-fixme", "ty-ignore", "zuban-ignore"]),
        ("a.py", "@no_type_check\ndef f(): ...\n", ["no-type-check"]),
        ("a.py", "# fmt: off\nx = 1  # fmt: skip\n", ["fmt-off", "fmt-skip"]),
        ("a.py", "# isort: skip_file\n# ruff: isort: off\n", ["isort-off", "isort-skip_file"]),
        ("a.py", "def f():  # pragma: no cover\n    pass  # PRAGMA no branch\n", ["no-branch", "no-cover"]),
        ("a.py", "import x  # deptry: ignore[DEP001]\n", ["deptry-ignore:DEP001"]),
        ("a.py", f"KEY = 'k'  # {_LEAK}\nTEH = 1  # {_SPELL} word\n", ["codespell-ignore:word", "gitleaks-allow"]),
        ("s.sh", "# shellcheck disable=SC2086,SC2016\n", ["shellcheck:SC2016", "shellcheck:SC2086"]),
        ("s.sh", "#shellcheck disable=all\n", ["shellcheck:all"]),
        ("s.sh", "echo $v # x # shellcheck source=/dev/null disable=SC2086\n", ["shellcheck:SC2086"]),
        ("justfile", "a:\n    # shellcheck disable=SC2086\n    echo $v\n", ["shellcheck:SC2086"]),
        ("bin/run", "#!/usr/bin/env bash\n# shellcheck disable=SC2086\n", ["shellcheck:SC2086"]),
        ("bin/tool", "#!/usr/bin/env python3\nx = 1  # noqa\n", ["noqa"]),
        ("a.ts", "// biome-ignore lint/style/noVar: why\n", ["biome-ignore:lint/style/noVar"]),
        ("a.tsx", "<p>don't</p> {/* biome-ignore lint: x */}\n", ["biome-ignore:lint"]),
        ("a.css", "/* biome-ignore-all lint/a/b: x */\n", ["biome-ignore-all:lint/a/b"]),
        (
            "a.ts",
            "// @ts-ignore\n// @ts-expect-error\n// eslint-disable-next-line no-var\n",
            ["eslint-disable:no-var", "ts-expect-error", "ts-ignore"],
        ),
        ("c.toml", f'key = "v"  # {_LEAK}\n', ["gitleaks-allow"]),
        ("a.py", f'k = "AKIA" + "{_LEAK}"\n', ["gitleaks-allow"]),
        ("a.md", f"token = abc `{_LEAK}`\n", ["gitleaks-allow"]),
        ("a.md", f"word <!-- {_SPELL} -->\n", ["codespell-ignore"]),
        ("a.py", f's = "word # {_SPELL} word"\n', ["codespell-ignore:word"]),
        ("a.gd", "var x = 1  # gdlint: ignore=no-var,no-arg\n", ["gdlint-ignore:no-arg", "gdlint-ignore:no-var"]),
        ("a.gd", "# gdlint:disable = max-line-length\n# fmt: off\n", ["fmt-off", "gdlint-disable:max-line-length"]),
        ("Dockerfile", "# hadolint ignore=DL3008,SC2086\nRUN x\n", ["hadolint-ignore:DL3008", "hadolint-ignore:SC2086"]),
        ("Dockerfile", "# hadolint global ignore=DL3008\n", ["hadolint-ignore:DL3008"]),
        ("Dockerfile", "# check=skip=RuleA,RuleB\n", ["buildkit-skip:RuleA", "buildkit-skip:RuleB"]),
        ("compose.yaml", "# dclint disable-file no-version-field\n", ["dclint-disable-file:no-version-field"]),
        (
            "compose.yaml",
            "# dclint disable\n# !yamlfmt!:ignore\n# prettier-ignore\n",
            ["dclint-disable", "prettier-ignore", "yamlfmt-ignore"],
        ),
        ("a.ts", "// prettier-ignore\n", ["prettier-ignore"]),
        ("a.cs", "#pragma warning disable CS0168, CA1822 // why\n", ["pragma-warning-disable:CA1822", "pragma-warning-disable:CS0168"]),
        ("a.cs", "    #pragma warning disable\n", ["pragma-warning-disable"]),
        ("a.cs", '[SuppressMessage("Style", "IDE0060:Remove", Justification = "x")]\n', ["suppress-message:IDE0060"]),
        ("a.cs", '[assembly: System.Diagnostics.CodeAnalysis.SuppressMessage("a", "CA1016")]\n', ["suppress-message:CA1016"]),
        ("a.ts", "/*\neslint-disable\n*/\n", ["eslint-disable"]),
        ("a.ts", "code(); /*\n  biome-ignore-all lint/a/b: x\n*/\n", ["biome-ignore-all:lint/a/b"]),
        ("a.py", "x = 1\rimport os  # noqa\r", ["noqa"]),
        ("bin/tool", "#!/usr/bin/env -S uv run --script\nx = 1  # noqa\n", ["noqa"]),
        ("n.ipynb", '{"cells": [{"cell_type": "code", "source": ["x = 1  # noqa\\n"]}]}', ["noqa"]),
    ],
)
def test_a_silencer_is_found(path: str, text: str, rules: list[str]) -> None:
    assert sorted(escape_rules.rules(escape_comments.comments(path, text))) == rules


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("a.py", '"""Never write # noqa or # type: ignore here."""\nx = "# noqa"\n'),
        ("a.py", "x = 1  # the noqa rule; a pragma for no one\n"),
        ("s.sh", 'echo "fix it with # shellcheck disable=SC2086"\n'),
        ("a.ts", 'const s = "// biome-ignore lint: x";\n'),
        ("README.md", "add `# noqa` and <!-- prettier-ignore -->\n"),
        ("a.cs", "#pragma warning restore CS0168\nvar s = 1;  // never SuppressMessage here\n"),
    ],
)
def test_a_string_or_a_doc_is_no_silencer(path: str, text: str) -> None:
    assert escape_rules.rules(escape_comments.comments(path, text)) == []


@given(st.sampled_from(["a.py", "a.sh", "a.ts", "a.ipynb", "bin/x", "a.md"]), st.text(max_size=200))
@settings(deadline=None)
def test_reading_the_comments_of_any_text_returns(path: str, text: str) -> None:
    assert isinstance(escape_rules.rules(escape_comments.comments(path, text)), list)


def test_a_repo_with_no_silencer_passes(repo: Repo) -> None:
    _based(repo, {"a.py": "x = 1\n"})
    assert _row(repo).verdict is Verdict.PASSING


def test_a_new_silencer_fails_naming_rule_and_file(repo: Repo) -> None:
    _based(repo, {"a.py": "x = 1\n"})
    repo.write("a.py", _NOQA)
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "noqa:S608" in row.evidence
    assert "a.py" in row.evidence


def test_the_lock_refuses_a_silencer_the_base_does_not_have(repo: Repo) -> None:
    _based(repo, {"a.py": "x = 1\n"})
    repo.write("a.py", _NOQA)
    repo.commit()
    code, out = _lock(repo)
    assert code == 1
    assert "noqa:S608" in out
    assert not (repo.root / escape_ledger.RECORD).exists()


def test_adoption_records_what_the_base_has_and_passes(repo: Repo) -> None:
    _based(repo, {"a.py": _NOQA})
    assert _row(repo).verdict is Verdict.FAILING
    assert _lock(repo)[0] == 0
    assert _row(repo).verdict is Verdict.PASSING, _row(repo).evidence


def test_a_count_does_not_move_to_another_file_or_rule(repo: Repo) -> None:
    _based(repo, {"a.py": _NOQA, "b.py": "x = 1\n"})
    _lock(repo)
    repo.write("a.py", "x = 1  # noqa\n")
    assert _row(repo).verdict is Verdict.FAILING
    repo.write("a.py", "x = 1\n")
    repo.write("b.py", _NOQA)
    assert _row(repo).verdict is Verdict.FAILING
    assert _lock(repo)[0] == 1


def test_a_removed_silencer_must_be_locked_out_of_the_record(repo: Repo) -> None:
    _based(repo, {"a.py": _NOQA})
    _lock(repo)
    repo.write("a.py", "x = 1\n")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "--lock" in row.remediation
    assert _lock(repo)[0] == 0
    assert _row(repo).verdict is Verdict.PASSING


@pytest.mark.parametrize("cheat", ["edit", "delete"])
def test_the_record_cannot_grow_against_the_base(repo: Repo, cheat: str) -> None:
    _based(repo, {"a.py": _NOQA, escape_ledger.RECORD: '{"noqa:S608 a.py": 1}\n'})
    repo.write("a.py", _NOQA + _NOQA)
    if cheat == "edit":
        repo.write(escape_ledger.RECORD, '{"noqa:S608 a.py": 2}\n')
        assert _row(repo).verdict is Verdict.FAILING
    else:
        (repo.root / escape_ledger.RECORD).unlink()
    repo.commit()
    assert _lock(repo)[0] == 1
    assert _row(repo).verdict is Verdict.FAILING


def test_a_committed_growth_does_not_become_the_base(repo: Repo) -> None:
    _based(repo, {"a.py": "x = 1\n"})
    repo.write("a.py", _NOQA)
    repo.write(escape_ledger.RECORD, '{"noqa:S608 a.py": 1}\n')
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/work", "HEAD")
    assert _row(repo).verdict is Verdict.FAILING


@pytest.mark.parametrize("target", ["code.md", "code.dat", "code.tmpl"])
def test_a_link_to_a_document_is_read_as_the_file_it_is_linted_as(repo: Repo, target: str) -> None:
    _based(repo, {"a.py": "x = 1\n", target: _NOQA})
    (repo.root / "m.py").symlink_to(target)
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "m.py" in row.evidence


def test_a_reused_old_name_gets_no_second_count(repo: Repo) -> None:
    body = "".join(f"v{i} = {i}\n" for i in range(20))
    _based(repo, {"a.py": _NOQA + body})
    _lock(repo)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("mv", "a.py", "b.py")
    repo.write("a.py", _NOQA)
    (repo.root / escape_ledger.RECORD).unlink()
    assert _lock(repo)[0] == 1
    assert _row(repo).verdict is Verdict.FAILING


def test_an_unknown_base_fails(repo: Repo) -> None:
    repo.write("a.py", _NOQA)
    repo.write(escape_ledger.RECORD, '{"noqa:S608 a.py": 1}\n')
    repo.commit()
    repo.git("branch", "-m", "work")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "base" in row.evidence


def test_a_renamed_file_keeps_its_count_once_locked(repo: Repo) -> None:
    body = "".join(f"v{i} = {i}\n" for i in range(20))
    _based(repo, {"a.py": _NOQA + body})
    _lock(repo)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("mv", "a.py", "b.py")
    assert _row(repo).verdict is Verdict.FAILING
    assert _lock(repo)[0] == 0
    assert _row(repo).verdict is Verdict.PASSING, _row(repo).evidence


def test_an_owner_approval_covers_its_count_of_one_rule_in_one_file(repo: Repo) -> None:
    _based(repo, {"a.py": "x = 1\n", "b.py": "x = 1\n"})
    repo.write(_STATE, _approval("noqa:S608", "a.py", 1))
    repo.write("a.py", _NOQA)
    assert _row(repo).verdict is Verdict.PASSING, _row(repo).evidence
    repo.write("a.py", _NOQA + _NOQA)
    assert _row(repo).verdict is Verdict.FAILING
    repo.write("a.py", _NOQA)
    repo.write("b.py", _NOQA)
    assert _row(repo).verdict is Verdict.FAILING


@pytest.mark.parametrize(
    "record",
    [
        _approval("noqa:S608", "a.py", 1, 'decided_by = "agent"\nconfirmed_on = 2026-12-20\n'),
        _approval("noqa:S608", "a.py", 1, ""),
        _approval("noqa:S608", "*.py", 1),
        _approval("noqa:*", "a.py", 1),
        _approval("noqa:S608", "a.py", 0),
        _approval("noqa:S608", "a.py", 5),
        '[[approval]]\nrule = "noqa:S608"\nfile = "a.py"\ncount = 1\ndecided_by = "owner"\nconfirmed_on = 2026-12-20\n',
    ],
    ids=["agent", "unsigned", "glob-file", "glob-rule", "no-count", "headroom", "no-reason"],
)
def test_an_approval_that_is_not_the_owners_exact_yes_fails(repo: Repo, record: str) -> None:
    _based(repo, {"a.py": "x = 1\n"})
    repo.write(_STATE, record)
    repo.write("a.py", _NOQA)
    assert _row(repo).verdict is Verdict.FAILING


def test_nothing_blueprint_ships_or_renders_silences_a_linter() -> None:
    src = Path(escape_ledger.__file__).resolve().parent
    shipped = [p for folder in ("just", "data", "recipes") for p in sorted((src / folder).rglob("*")) if p.is_file() and p.suffix != ".pyc"]
    found = {p.name: escape_rules.rules(escape_comments.comments(str(p), p.read_text(encoding="utf-8"))) for p in shipped}
    assert {name: rules for name, rules in found.items() if rules} == {}


_PROJECT = '[project]\nname = "c"\nversion = "0.1.0"\n'


def _judge_settings(repo: Repo, *, lock_it: bool = False) -> tuple[int, str]:
    code, lines = escape_ledger.command(repo.root, _TODAY, lock_it=lock_it)
    return code, "\n".join(lines)


_PLANTS = [
    ("pyproject.toml", '[tool.codespell]\nskip = "a,*/ui/*"\n', "codespell.skip=*/ui/*"),
    ("pyproject.toml", '[tool.codespell]\nignore-words-list = "ba,te"\n', "codespell.ignore-words-list=te"),
    (".codespellrc", "[codespell]\nskip = dist\n", "codespell.skip=dist"),
    ("setup.cfg", "[codespell]\nignore_words_list = ba\n", "codespell.ignore-words-list=ba"),
    ("pyproject.toml", '[tool.coverage.run]\nomit = ["*/tests/*"]\n', "coverage.omit=*/tests/*"),
    (
        "pyproject.toml",
        '[tool.coverage.report]\nexclude_also = ["raise NotImplementedError"]\n',
        "coverage.exclude-also=raise NotImplementedError",
    ),
    (".coveragerc", "[run]\nomit =\n    a.py\n    b.py\n", "coverage.omit=b.py"),
    (
        "pyproject.toml",
        '[tool.importlinter]\n[[tool.importlinter.contracts]]\nname = "n"\nignore_imports = ["a -> b"]\n',
        "importlinter.ignore-imports=a -> b",
    ),
    (".importlinter", "[importlinter]\n[importlinter:contract:x]\nignore_imports =\n    a -> b\n", "importlinter.ignore-imports=a -> b"),
    (".shellcheckrc", "# why\ndisable=SC2086,SC2046\n", "shellcheck.disable=SC2046"),
    (".config/gitleaks.toml", "[[allowlists]]\npaths = ['''tests/.*''']\n", "gitleaks.paths=tests/.*"),
    (".gitleaks.toml", '[allowlist]\nregexes = ["abc"]\n', "gitleaks.regexes=abc"),
    (".gitleaks.toml", '[[rules]]\nid = "r"\n[[rules.allowlists]]\nstopwords = ["ex"]\n', "gitleaks.stopwords=ex"),
    (".gitleaks.toml", '[extend]\ndisabledRules = ["generic-api-key"]\n', "gitleaks.disabledRules=generic-api-key"),
    (".gitleaksignore", "# why\nabc:file:rule:1\n", "gitleaks.fingerprint=abc:file:rule:1"),
    ("pyproject.toml", '[tool.deptry]\nextend_exclude = ["dist"]\n', "deptry.extend-exclude=dist"),
    ("pyproject.toml", '[tool.deptry]\nignore = ["DEP002"]\n', "deptry.ignore=DEP002"),
    ("pyproject.toml", '[tool.deptry.per_rule_ignores]\nDEP001 = ["playwright"]\n', "deptry.per-rule-ignores.DEP001=playwright"),
]


@pytest.mark.parametrize(("path", "text", "found"), _PLANTS)
def test_an_ignore_planted_in_a_tools_settings_fails(repo: Repo, path: str, text: str, found: str) -> None:
    _based(repo, {"README.md": "x\n"})
    repo.write(path, text)
    code, said = _judge_settings(repo)
    assert code == 1
    assert _as_rule(found) in said
    assert _judge_settings(repo, lock_it=True)[0] == 1, "a new ignore cannot be frozen"


def _as_rule(found: str) -> str:
    return "setting:" + found.replace("%", "%25").replace(" ", "%20").replace("*", "%2A").replace("?", "%3F")


@pytest.mark.parametrize("held", [False, True])
def test_existing_ignores_are_frozen_once_and_only_shrink(repo: Repo, *, held: bool) -> None:
    old = {"pyproject.toml": _PROJECT + '[tool.codespell]\nskip = "a,b"\n'}
    if held:
        old[".config/escapes.json"] = "{}\n"
        old[".config/rule-floor.json"] = "{}\n"
    _based(repo, old)
    assert _judge_settings(repo)[0] == 1
    code, said = _judge_settings(repo, lock_it=True)
    assert code == 0, said
    assert _judge_settings(repo)[0] == 0
    repo.write("pyproject.toml", _PROJECT + '[tool.codespell]\nskip = "a,c"\n')
    assert _judge_settings(repo, lock_it=True)[0] == 1
    repo.write("pyproject.toml", _PROJECT + '[tool.codespell]\nskip = "a"\n')
    assert _judge_settings(repo)[0] == 1, "the record must shrink with the file"
    assert _judge_settings(repo, lock_it=True)[0] == 0


def test_the_owners_approval_is_the_exit(repo: Repo) -> None:
    _based(repo, {"README.md": "x\n"})
    repo.write(".shellcheckrc", "disable=SC2086\n")
    repo.write(
        ".config/blueprint.toml",
        '[[approval]]\nrule = "setting:shellcheck.disable=SC2086"\nfile = ".shellcheckrc"\ncount = 1\nreason = "why"\n'
        'decided_by = "owner"\nconfirmed_on = 2026-12-20\n',
    )
    code, said = _judge_settings(repo)
    assert code == 0, said


@pytest.mark.parametrize(
    ("path", "text", "said"),
    [
        (
            "pyproject.toml",
            '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n[tool.ruff.lint.per-file-ignores]\n"a.py" = ["E501"]\n',
            "E501",
        ),
        ("sub/ruff.toml", "[lint]\nextend-select = ['E501']\n", "does not reach the floor"),
        (
            "pyproject.toml",
            '[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n[tool.pyrefly.errors]\nbad-return = false\n',
            "bad-return",
        ),
    ],
)
def test_the_rule_floor_already_refuses_the_linter_and_type_ignores(repo: Repo, path: str, text: str, said: str) -> None:
    repo.write("pyproject.toml", _PROJECT + '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n')
    repo.write(path, text)
    repo.write("a.py", "")
    repo.write("sub/b.py", "")
    assert said in "\n".join(floor.problems(repo.root, _TODAY))


_RUFF_HEAD = '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n'
_PYREFLY_HEAD = '[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n'


@pytest.mark.parametrize(
    ("old", "more", "key"),
    [
        (
            '[tool.ruff.lint.per-file-ignores]\n"src/**/*.py" = ["T201"]\n',
            '[tool.ruff.lint.per-file-ignores]\n"src/**/*.py" = ["T201", "S101"]\n',
            "per-file-ignores",
        ),
        (
            "[tool.pyrefly.errors]\nbad-return = false\n",
            "[tool.pyrefly.errors]\nbad-return = false\nbad-assignment = false\n",
            "bad-",
        ),
    ],
)
def test_linter_and_type_ignores_the_base_holds_are_frozen_and_pass_the_floor(repo: Repo, old: str, more: str, key: str) -> None:
    head = _PROJECT + _RUFF_HEAD + _PYREFLY_HEAD
    _based(repo, {"pyproject.toml": head + old, "src/a.py": ""})
    assert key in "\n".join(floor.problems(repo.root, _TODAY))
    code, said = _judge_settings(repo, lock_it=True)
    assert code == 0, said
    assert floor.problems(repo.root, _TODAY) == []
    repo.write("pyproject.toml", head + more)
    assert key in "\n".join(floor.problems(repo.root, _TODAY))
    assert _judge_settings(repo, lock_it=True)[0] == 1


def test_an_ignore_the_floor_already_holds_an_approval_for_needs_no_second_one(repo: Repo) -> None:
    head = _PROJECT + _RUFF_HEAD + _PYREFLY_HEAD
    _based(repo, {"src/a.py": "", "pyproject.toml": head})
    repo.write("pyproject.toml", head + '[tool.ruff.lint.extend-per-file-ignores]\n"src/a.py" = ["ANN"]\n')
    repo.write(".config/blueprint.toml", _approval("ignore:ANN", "src/a.py", 1))
    code, said = _judge_settings(repo)
    assert code == 0, said


def test_a_ruff_chain_that_loops_does_not_reach_the_floor(repo: Repo) -> None:
    repo.write("ruff.toml", 'extend = "other.toml"\n')
    repo.write("other.toml", 'extend = "ruff.toml"\n')
    assert not floor.reaches(repo.root, "ruff.toml", _TODAY)


_ORDER = ("origin/HEAD", "origin/main", "origin/master", "main", "master", "@{upstream}")
_SHAPES = {
    "origin-head": {"refs/remotes/origin/main": 3, "refs/remotes/origin/HEAD": 1, "refs/heads/main": 2},
    "origin-main": {"refs/remotes/origin/main": 1, "refs/remotes/origin/master": 2, "refs/heads/master": 3},
    "origin-master": {"refs/remotes/origin/master": 2, "refs/heads/main": 1},
    "local-main": {"refs/heads/main": 1, "refs/heads/master": 2},
    "local-master": {"refs/heads/master": 2},
    "a-tag-called-main": {"refs/tags/main": 1, "refs/heads/main": 2},
    "upstream-only": {"refs/heads/other": 2},
    "nothing": dict[str, int](),
    "unrelated-origin-main": {"refs/remotes/origin/main": -1, "refs/heads/master": 2},
}


def _shaped(repo: Repo, shape: dict[str, int]) -> None:
    repo.git("init", "-q", "-b", "work")
    made: list[str] = []
    for number in range(4):
        repo.git("commit", "-q", "--allow-empty", "-m", f"c{number}")
        made.append(repo.git("rev-parse", "HEAD").strip())
    stranger = repo.git("commit-tree", "-m", "x", repo.git("mktree").strip()).strip() if -1 in shape.values() else ""
    for ref, number in shape.items():
        repo.git("update-ref", ref, stranger if number < 0 else made[number])
    if "refs/heads/other" in shape:
        repo.git("branch", "-q", "--set-upstream-to=other")


def _first_of_the_order(repo: Repo) -> str | None:
    for ref in _ORDER:
        with contextlib.suppress(subprocess.CalledProcessError):
            return repo.git("merge-base", "HEAD", ref).strip()
    return None


@pytest.mark.parametrize("name", _SHAPES)
def test_the_base_is_the_first_ref_of_the_order_found_in_few_git_starts(repo: Repo, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    _shaped(repo, _SHAPES[name])
    wanted = _first_of_the_order(repo)
    trace = repo.root.parent / "trace"
    monkeypatch.setenv("GIT_TRACE2_EVENT", str(trace))
    assert escape_scan.base_of(repo.root) == wanted
    starts = sum('"event":"start"' in line for line in trace.read_text().splitlines())
    assert starts <= (3 if name == "unrelated-origin-main" else 2)
