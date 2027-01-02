from __future__ import annotations

import contextlib
import json
import re
import subprocess
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.tools import comments as escape_comments
from blueprint.tools import silencers as escape_rules
from hypothesis import given, settings
from hypothesis import strategies as st
from python.blueprint.tests.apply_plan_support import audit_checks

from blueprint import escape_ledger, escape_scan, floor, gate_lower

if TYPE_CHECKING:
    from collections.abc import Sequence

    from blueprint.tally import Row
    from blueprint.testing import Repo

_ID = "stack.inline-escapes"
_TODAY = date(2026, 12, 25)
_STATE = ".config/blueprint.toml"
_NOQA = "x = 1  # noqa: S608\n"
_LEAK = "gitleaks@allow".replace("@", ":")
_SPELL = "codespell@ignore".replace("@", ":")


@pytest.fixture
def repo(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> Repo:
    audit_checks(monkeypatch, _ID)
    return repo


def _row(repo: Repo) -> Row:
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


@pytest.mark.parametrize("prefix", ["tests/fixtures", "evals/case/fixtures", "backend/tests/fixtures"])
@pytest.mark.parametrize("recorded", [False, True])
@pytest.mark.parametrize(
    ("ledger", "body"),
    [(escape_ledger.SILENCERS, _NOQA), (escape_ledger.CONSTRUCT_LEDGER, "from typing import Any\nvalue: Any\n")],
)
def test_sample_silencers_have_no_historical_allowance(
    repo: Repo, prefix: str, ledger: escape_ledger.Ledger, body: str, *, recorded: bool
) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "backend"\nversion = "0"\n')
    frozen = f"{prefix}/bad.py"
    rule = "noqa:S608" if ledger is escape_ledger.SILENCERS else "any"
    files = {frozen: body}
    if recorded:
        files[ledger.record] = json.dumps({f"{rule} {frozen}": 1})
    _based(repo, files)
    assert not ledger.measure(repo.root, None)
    assert ledger.at_commit is not None
    assert not ledger.at_commit(repo.root, "HEAD", [frozen])
    (repo.root / "src").mkdir()
    repo.git("mv", frozen, "src/bad.py")
    assert escape_ledger.judge(repo.root, _TODAY, ledger).grown


@pytest.mark.parametrize("committed", [False, True])
@pytest.mark.parametrize(
    ("ledger", "body", "rule"),
    [(escape_ledger.SILENCERS, _NOQA, "noqa:S608"), (escape_ledger.CONSTRUCT_LEDGER, "from typing import Any\nvalue: Any\n", "any")],
)
def test_moving_real_silencers_into_samples_cannot_hide_growth(
    repo: Repo, ledger: escape_ledger.Ledger, body: str, rule: str, *, committed: bool
) -> None:
    _based(repo, {"bad.py": body, ledger.record: json.dumps({f"{rule} bad.py": 1})})
    target = "tests/fixtures/bad.py"
    (repo.root / "tests/fixtures").mkdir(parents=True)
    repo.git("mv", "bad.py", target)
    if committed:
        repo.commit()
    repo.write(target, body * 2)
    assert ledger.measure(repo.root, None)[rule, target] == 2
    assert escape_ledger.judge(repo.root, _TODAY, ledger).grown


def _approval(rule: str, file: str, count: int, extra: str = 'decided_by = "owner"\nconfirmed_on = 2026-12-20\n') -> str:
    return f'[[approval]]\nrule = "{rule}"\nfile = "{file}"\ncount = {count}\nreason = "agreed"\n{extra}'


@pytest.mark.parametrize(
    "case",
    [
        (escape_ledger.SILENCERS, "a.py", _NOQA, "noqa:S608 a.py"),
        (escape_ledger.CONSTRUCT_LEDGER, "a.py", "from typing import Any\nx: Any\n", "any a.py"),
        (escape_ledger.SETTINGS, ".shellcheckrc", "disable=SC2086\n", "setting:shellcheck.disable=SC2086 .shellcheckrc"),
    ],
)
@pytest.mark.parametrize("change", ["fallen", "removed", "added", "grown", "moved", "push"])
def test_gate_lowering_keeps_each_ledger_shrink_only(repo: Repo, case: tuple[escape_ledger.Ledger, str, str, str], change: str) -> None:
    ledger, path, text, key = case
    record = json.dumps({key: 2}) + "\n"
    samples = [f"evals/x/fixtures/{ledger.record}", f"tests/fixtures/{ledger.record}"]
    _based(repo, {path: text * 2, ledger.record: record, **dict.fromkeys(samples, record)})
    repo.write(path, text)
    env: dict[str, str] = {}
    if change == "removed":
        repo.write(path, "")
    elif change == "added":
        repo.write("new/" + path, text)
    elif change == "grown":
        repo.write(path, text * 3)
    elif change == "moved":
        (repo.root / "moved").mkdir()
        repo.git("mv", path, "moved/" + path)
    elif change == "push":
        env["PRE_COMMIT_TO_REF"] = "refs/heads/main"
    lines = gate_lower.run(repo.root, env)
    for sample in samples:
        assert (repo.root / sample).read_bytes() == record.encode()
    judged = escape_ledger.judge(repo.root, _TODAY, ledger)
    if change in {"added", "grown", "push"}:
        assert (repo.root / ledger.record).read_text() == record
        assert judged.problems
        assert lines == []
    else:
        assert not judged.problems
        assert list(json.loads((repo.root / ledger.record).read_text()).values()) == ([] if change == "removed" else [1])
        assert lines == [f"lowered 1 counts in {ledger.record}: commit it with your change"]
        if change == "fallen":
            repo.write(path, "")
            assert gate_lower.run(repo.root, env) == lines
            assert (repo.root / ledger.record).read_bytes() == b"{}\n"


def test_automatic_lowering_keeps_missing_records_absent(repo: Repo) -> None:
    _based(repo, {"a.py": _NOQA})
    repo.write("a.py", "")
    assert gate_lower.run(repo.root, {}) == []
    assert all(not (repo.root / ledger.record).exists() for ledger, _ in escape_ledger.LEDGERS)


@pytest.mark.parametrize(
    ("path", "text", "rules"),
    [
        ("a.py", "x = 1  # noqa\n", ["noqa"]),
        ("a.py", "x = 1  #NOQA:E501,S608\n", ["noqa:E501", "noqa:S608"]),
        ("a.py", "# ruff: noqa\n", ["file-noqa"]),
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
        ("Dockerfile", "# check=skip=RuleA,RuleB\n", ["buildkit-skip:RuleA", "buildkit-skip:RuleB"]),
        ("compose.yaml", "# dclint disable-file no-version-field\n", ["dclint-disable-file:no-version-field"]),
        (
            "compose.yaml",
            "# dclint disable\n# !yamlfmt!:ignore\n# prettier-ignore\n",
            ["dclint-disable", "prettier-ignore", "yamlfmt-ignore"],
        ),
        ("a.cs", "#pragma warning disable CS0168, CA1822 // why\n", ["pragma-warning-disable:CA1822", "pragma-warning-disable:CS0168"]),
        ("a.cs", '[SuppressMessage("Style", "IDE0060:Remove", Justification = "x")]\n', ["suppress-message:IDE0060"]),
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
def test_comment_analysis_returns_rules_or_a_file_specific_parse_error(path: str, text: str) -> None:
    try:
        found = escape_comments.comments(path, text)
    except ValueError:
        with pytest.raises(ValueError, match=re.escape(path)):
            escape_comments.comments(path, text)
        return
    assert isinstance(escape_rules.rules(found), list)


@pytest.mark.parametrize(("path", "text"), [("a.py", '"""unterminated\n# noqa\n'), ("a.ipynb", '{"cells": broken # noqa')])
def test_incomplete_comment_analysis_cannot_pass(repo: Repo, path: str, text: str) -> None:
    _based(repo, {path: ""})
    repo.write(path, text)
    row = _row(repo)
    assert row.verdict in {Verdict.FAILING, Verdict.NOT_CHECKED}
    assert path in row.evidence
    assert "cannot parse comments" in row.evidence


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


@pytest.mark.parametrize("edited", [False, True])
def test_a_renamed_file_keeps_its_count_once_locked(repo: Repo, *, edited: bool) -> None:
    body = "".join(f"v{i} = {i}\n" for i in range(20))
    _based(repo, {"a.py": _NOQA + body})
    _lock(repo)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    if edited:
        repo.write("a.py", _NOQA + "".join(f"new{i} = {i}\n" for i in range(100)))
        repo.commit()
    repo.git("mv", "a.py", "b.py")
    assert _row(repo).verdict is Verdict.FAILING
    assert _lock(repo)[0] == 0
    assert _row(repo).verdict is Verdict.PASSING, _row(repo).evidence


@pytest.mark.parametrize("last_move_committed", [False, True])
def test_exact_move_history_preserves_a_rewritten_files_record(repo: Repo, *, last_move_committed: bool) -> None:
    _based(repo, {"a.py": _NOQA + "".join(f"v{i} = {i}\n" for i in range(20))})
    assert _lock(repo)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.write("a.py", _NOQA + "".join(f"rewritten{i} = {i}\n" for i in range(100)))
    repo.commit()
    repo.git("mv", "a.py", "middle.py")
    repo.commit()
    repo.git("mv", "middle.py", "b.py")
    if last_move_committed:
        repo.commit()
    code, said = _lock(repo)
    assert code == 0, said
    assert _row(repo).verdict is Verdict.PASSING, _row(repo).evidence
    repo.write("unrelated.py", _NOQA + "".join(f"v{i} = {i}\n" for i in range(20)))
    repo.commit()
    code, said = _lock(repo)
    assert code == 1
    assert "unrelated.py" in said
    assert "the base allows 0" in said


def test_a_moved_file_that_got_worse_still_fails(repo: Repo) -> None:
    body = "".join(f"v{i} = {i}\n" for i in range(20))
    _based(repo, {"a.py": _NOQA + body})
    assert _lock(repo)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.write("a.py", _NOQA + "".join(f"rewritten{i} = {i}\n" for i in range(100)))
    repo.commit()
    repo.git("mv", "a.py", "b.py")
    repo.commit()
    repo.write("b.py", _NOQA + _NOQA + "rewritten = 1\n")
    repo.write(escape_ledger.RECORD, '{"noqa:S608 b.py": 2}\n')
    code, said = _lock(repo)
    assert code == 1
    assert "record 2, the base allows 1" in said


@pytest.mark.parametrize("reused", ["source", "destination", "intermediate"])
def test_exact_move_history_cannot_transfer_a_record_to_a_reused_path(repo: Repo, reused: str) -> None:
    files = {"a.py": _NOQA + "".join(f"v{i} = {i}\n" for i in range(20))}
    if reused == "destination":
        files["b.py"] = "original = 1\n"
    _based(repo, files)
    assert _lock(repo)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.write("a.py", _NOQA + "".join(f"rewritten{i} = {i}\n" for i in range(100)))
    repo.commit()
    if reused == "destination":
        repo.git("rm", "b.py")
        repo.commit()
    repo.git("mv", "a.py", "middle.py")
    repo.commit()
    if reused == "intermediate":
        repo.git("rm", "middle.py")
        repo.commit()
        repo.write("middle.py", _NOQA + "different = 1\n")
        repo.commit()
    repo.git("mv", "middle.py", "b.py")
    repo.commit()
    if reused == "source":
        repo.write("a.py", "replacement = 1\n")
    repo.write(escape_ledger.RECORD, '{"noqa:S608 b.py": 1}\n')
    code, said = _lock(repo)
    assert code == 1
    assert "b.py" in said
    assert "the base allows 0" in said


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


@pytest.mark.parametrize(
    ("config", "setting"),
    [
        ("pyproject.toml", '[tool.deptry]\nextend_exclude = ["{pattern}"]\n'),
        ("pyproject.toml", '[tool.deptry]\nexclude = ["{pattern}"]\n'),
        ("pyproject.toml", '[tool.codespell]\nskip = "{pattern}"\n'),
        (".codespellrc", "[codespell]\nskip = {pattern}\n"),
        ("pyproject.toml", '[tool.coverage.run]\nomit = ["{pattern}"]\n'),
    ],
)
@pytest.mark.parametrize("pattern", ["tests/fixtures", "evals/*", "evals/**/fixtures/**"])
def test_only_sample_paths_in_a_setting_need_no_approval(repo: Repo, config: str, setting: str, pattern: str) -> None:
    _based(repo, {"pyproject.toml": _PROJECT})
    repo.write("tests/fixtures/sample.py", "")
    repo.write("evals/skills/fixtures/sample.py", "")
    repo.write(config, (_PROJECT if config == "pyproject.toml" else "") + setting.format(pattern=pattern))
    code, said = _judge_settings(repo)
    assert code == 0, said
    assert _row(repo).verdict is Verdict.PASSING


@pytest.mark.parametrize(
    ("setting", "sample", "ordinary"),
    [
        ('[tool.deptry]\nextend_exclude = ["evals/*"]\n', "evals/a/fixtures/x.py", "evals/run.py"),
        ('[tool.codespell]\nskip = "evals/*"\n', "evals/a/fixtures/x.py", "evals/readme.txt"),
        ('[tool.codespell]\nskip = "*/fixtures/*"\n', "tests/fixtures/x.py", "src/nested/fixtures/x.py"),
        ('[tool.coverage.run]\nomit = ["evals/*"]\n', "evals/a/fixtures/x.py", "evals/run.py"),
        ('[tool.deptry]\nextend_exclude = ["tests/fixtures/missing"]\n', "tests/fixtures/x.py", ""),
        ('[tool.deptry]\nextend_exclude = ["scratch/tests/fixtures"]\n', "scratch/tests/fixtures/x.py", ""),
        ('[tool.deptry]\nignore = ["tests/fixtures"]\n', "tests/fixtures/x.py", ""),
        ('[tool.deptry.per_rule_ignores]\nDEP001 = ["tests/fixtures"]\n', "tests/fixtures/x.py", ""),
        ('[tool.ruff.lint.per-file-ignores]\n"tests/fixtures/*" = ["E501"]\n', "tests/fixtures/x.py", ""),
    ],
)
def test_an_exclusion_needs_matches_and_only_sample_data(repo: Repo, setting: str, sample: str, ordinary: str) -> None:
    _based(repo, {"pyproject.toml": _PROJECT})
    repo.write(sample, "")
    if ordinary:
        repo.write(ordinary, "")
    repo.write("pyproject.toml", _PROJECT + setting)
    assert _judge_settings(repo)[0] == 1
    assert _row(repo).verdict is Verdict.FAILING


def test_sample_exclusions_are_relative_to_the_config_and_project(repo: Repo) -> None:
    _based(repo, {"pyproject.toml": '[tool.uv.workspace]\nmembers = ["packages/*"]\n'})
    repo.write("packages/app/pyproject.toml", _PROJECT + '[tool.deptry]\nextend_exclude = ["evals/*"]\n')
    repo.write("packages/app/evals/a/fixtures/x.py", "")
    repo.write("evals/run.py", "")
    assert _judge_settings(repo)[0] == 0
    repo.write("packages/app/evals/run.py", "")
    assert _judge_settings(repo)[0] == 1


def test_a_recorded_sample_only_exclusion_is_free_and_can_be_locked_out(repo: Repo) -> None:
    record = '{"setting:deptry.extend-exclude=evals/skills/fixtures pyproject.toml": 1}\n'
    _based(
        repo,
        {
            "pyproject.toml": _PROJECT + '[tool.deptry]\nextend_exclude = ["evals/skills/fixtures"]\n',
            "evals/skills/fixtures/sample.py": "",
            escape_ledger.SETTINGS_RECORD: record,
        },
    )
    assert _judge_settings(repo)[0] == 0
    assert _row(repo).verdict is Verdict.PASSING
    assert escape_ledger.judge(repo.root, _TODAY, escape_ledger.SETTINGS).debt == {}
    assert _judge_settings(repo, lock_it=True)[0] == 0
    assert (repo.root / escape_ledger.SETTINGS_RECORD).read_text().strip() == "{}"


@pytest.mark.parametrize(
    ("path", "setting"),
    [
        ("pyproject.toml", '[tool.ruff]\nexclude = ["src"]\n'),
        ("pyproject.toml", '[tool.ruff]\nextend-exclude = ["src"]\n'),
        ("ruff.toml", '[lint]\nexclude = ["src"]\n'),
        (".ruff.toml", '[format]\nexclude = ["src"]\n'),
        ("pyproject.toml", '[tool.pyrefly]\nproject-excludes = ["src"]\n'),
        ("pyrefly.toml", 'project-excludes = ["src"]\n'),
    ],
)
def test_path_settings_outside_the_escape_ledger_stay_uncounted(repo: Repo, path: str, setting: str) -> None:
    _based(repo, {"pyproject.toml": _PROJECT, "src/app.py": ""})
    repo.write(path, (_PROJECT if path == "pyproject.toml" else "") + setting)
    assert _judge_settings(repo)[0] == 0


def _path_settings(tool: str, patterns: Sequence[str], code: str = "T201") -> str:
    if tool == "ruff":
        return "[tool.ruff.lint.per-file-ignores]\n" + "".join(f'"{pattern}" = ["{code}"]\n' for pattern in patterns)
    return "[tool.deptry]\nextend_exclude = [" + ", ".join(json.dumps(pattern) for pattern in patterns) + "]\n"


def _based_path_setting(repo: Repo, tool: str, pattern: str) -> None:
    _based(
        repo,
        {
            "pyproject.toml": _PROJECT + _path_settings(tool, [pattern]),
            "src/evals/app/__main__.py": 'value = "app"\n',
            "src/evals/other/__main__.py": 'value = "other"\n',
            "src/evals/other/data.txt": "data\n",
            "unrelated/a.txt": "unrelated\n",
        },
    )
    assert _judge_settings(repo, lock_it=True)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")


@pytest.mark.parametrize(
    ("tool", "old", "new"),
    [
        ("deptry", "src/evals", "evals"),
        ("deptry", "src/evals/app", "evals/app"),
        ("ruff", "src/evals/*/__main__.py", "evals/*/__main__.py"),
    ],
)
@pytest.mark.parametrize("record_moved", [False, True])
def test_a_setting_follows_exactly_the_files_git_renamed(repo: Repo, tool: str, old: str, new: str, *, record_moved: bool) -> None:
    _based_path_setting(repo, tool, old)
    repo.write("src/evals/app/__init__.py", "")
    repo.write("src/evals/app/exports.py", "from evals.old.one import first\nfrom evals.old.two import second\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("mv", "src/evals", "evals")
    repo.write("evals/app/exports.py", "from evals.new.one import first\nfrom evals.new.two import second\n")
    repo.write("pyproject.toml", _PROJECT + _path_settings(tool, [new]))
    key = _as_rule(f"ruff.per-file-ignores={new}:T201" if tool == "ruff" else f"deptry.extend-exclude={new}") + " pyproject.toml"
    if record_moved:
        repo.write(escape_ledger.SETTINGS_RECORD, json.dumps({key: 1}) + "\n")
    code, said = _judge_settings(repo, lock_it=True)
    assert code == 0, said
    assert _judge_settings(repo)[0] == 0
    assert json.loads((repo.root / escape_ledger.SETTINGS_RECORD).read_text()) == {key: 1}


def test_a_setting_in_a_moved_config_keeps_the_same_covered_files(repo: Repo) -> None:
    _based(repo, {"pyproject.toml": _PROJECT + '[tool.codespell]\nskip = "docs/research/*"\n', "docs/research/report.md": "held\n"})
    assert _judge_settings(repo, lock_it=True)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.write("python/.keep", "")
    repo.git("mv", "pyproject.toml", "python/pyproject.toml")
    repo.write("python/pyproject.toml", _PROJECT + '[tool.codespell]\nskip = "../docs/research/*"\n')
    code, said = _judge_settings(repo, lock_it=True)
    assert code == 0, said


@pytest.mark.parametrize("widened", [False, True])
def test_a_secret_scan_path_follows_the_same_renamed_file(repo: Repo, *, widened: bool) -> None:
    old = '[[allowlists]]\npaths = ["packages/demo/test_cost\\\\.py"]\n'
    _based(repo, {"pyproject.toml": _PROJECT, ".config/gitleaks.toml": old, "packages/demo/test_cost.py": "held\n"})
    assert _judge_settings(repo, lock_it=True)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("mv", "packages", "python")
    repo.write(".config/gitleaks.toml", old.replace("packages/", "python/"))
    if widened:
        repo.write("python/demo/test_cost.py.extra", "new\n")
    code, said = _judge_settings(repo, lock_it=True)
    assert (code != 0) is widened, said


@pytest.mark.parametrize("tool", ["deptry", "ruff"])
@pytest.mark.parametrize("change", ["widened", "extra-file", "old-present", "unrelated-rename", "duplicated", "reused-name"])
def test_a_setting_cannot_use_a_rename_to_cover_different_files(repo: Repo, tool: str, change: str) -> None:
    old = "src/evals/app" if tool == "deptry" else "src/evals/*/__main__.py"
    new = old.removeprefix("src/")
    _based_path_setting(repo, tool, old)
    if change == "unrelated-rename":
        repo.git("mv", "unrelated/a.txt", "unrelated/b.txt")
        repo.write("evals/app/__main__.py", 'value = "new"\n')
    else:
        repo.git("mv", "src/evals", "evals")
    patterns = [new]
    if change == "widened":
        patterns = ["evals/**"]
    elif change == "extra-file":
        repo.write("evals/app/extra.py" if tool == "deptry" else "evals/extra/__main__.py", "extra = 1\n")
    elif change == "old-present":
        patterns.append(old)
    elif change == "duplicated":
        patterns.append(new + "/**" if tool == "deptry" else "evals/**/__main__.py")
    elif change == "reused-name":
        patterns = ["**/" + new]
        repo.write("src/evals/app/__main__.py", 'value = "reused"\n')
    repo.write("pyproject.toml", _PROJECT + _path_settings(tool, patterns))
    assert _judge_settings(repo)[0] == 1
    assert _judge_settings(repo, lock_it=True)[0] == 1


def test_a_renamed_per_file_ignore_cannot_change_its_rule_code(repo: Repo) -> None:
    _based_path_setting(repo, "ruff", "src/evals/*/__main__.py")
    repo.git("mv", "src/evals", "evals")
    repo.write("pyproject.toml", _PROJECT + _path_settings("ruff", ["evals/*/__main__.py"], "T203"))
    assert _judge_settings(repo)[0] == 1
    assert _judge_settings(repo, lock_it=True)[0] == 1


@pytest.mark.parametrize("endpoint", ["importer", "imported"])
@pytest.mark.parametrize("changed_other", [False, True])
def test_an_import_ignore_follows_only_its_renamed_endpoint(repo: Repo, endpoint: str, *, changed_other: bool) -> None:
    edge = "app.first -> app.second"
    config = '[tool.importlinter]\nroot_packages = ["app"]\n[[tool.importlinter.contracts]]\nignore_imports = ["{}"]\n'
    _based(
        repo,
        {
            "pyproject.toml": _PROJECT + config.format(edge),
            "src/app/__init__.py": "",
            "src/app/first.py": "first = 1\n",
            "src/app/second.py": "second = 2\n",
        },
    )
    assert _judge_settings(repo, lock_it=True)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    name, other = ("first", "second") if endpoint == "importer" else ("second", "first")
    repo.git("mv", f"src/app/{name}.py", "src/app/renamed.py")
    edge = edge.replace(f"app.{name}", "app.renamed")
    if changed_other:
        edge = edge.replace(f"app.{other}", "app.unmoved")
    repo.write("pyproject.toml", _PROJECT + config.format(edge))
    code, said = _judge_settings(repo, lock_it=True)
    assert code == int(changed_other), said
    if not changed_other:
        assert _judge_settings(repo)[0] == 0


def test_an_import_ignore_cannot_change_an_unmoved_edge(repo: Repo) -> None:
    config = '[tool.importlinter]\nroot_packages = ["app"]\n[[tool.importlinter.contracts]]\nignore_imports = ["app.first -> app.{}"]\n'
    _based(repo, {"pyproject.toml": _PROJECT + config.format("second"), "src/app/first.py": "first = 1\n"})
    assert _judge_settings(repo, lock_it=True)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.write("pyproject.toml", _PROJECT + config.format("different"))
    assert _judge_settings(repo)[0] == 1
    assert _judge_settings(repo, lock_it=True)[0] == 1


def test_a_renamed_exclusion_of_only_sample_data_leaves_no_debt(repo: Repo) -> None:
    _based(
        repo,
        {
            "pyproject.toml": _PROJECT + _path_settings("deptry", ["src/evals"]),
            "src/evals/skills/fixtures/sample.py": "sample = 1\n",
        },
    )
    assert _judge_settings(repo, lock_it=True)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("mv", "src/evals", "evals")
    repo.write("pyproject.toml", _PROJECT + _path_settings("deptry", ["evals"]))
    assert _judge_settings(repo)[0] == 0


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
