from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.tools import setting_ignores

from blueprint import apply, escape_ledger

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ID = "stack.inline-escapes"
_STATE = ".config/blueprint.toml"
_TODAY = date(2026, 12, 25)


def _settings_base(repo: Repo, files: dict[str, str]) -> None:
    for path, text in files.items():
        repo.write(path, text)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("checkout", "-q", "-b", "work")


def _settings_judgment(repo: Repo, *, lock_it: bool = False) -> tuple[int, str]:
    code, lines = escape_ledger.command(repo.root, _TODAY, lock_it=lock_it)
    return code, "\n".join(lines)


def _setting_key(found: str) -> str:
    key, _, value = found.partition("=")
    return setting_ignores.rule(key, value)


_PLANTS = [
    ("knip.json", '{"ignoreDependencies": ["unused"]}', "knip.ignoreDependencies=unused"),
    ("knip.jsonc", '{/* note */ "workspaces": {"ui": {"ignore": ["old.ts"]}}}', "knip.workspaces.ui.ignore=old.ts"),
    (
        ".dependency-cruiser.cjs",
        'module.exports = {options: {exclude: {path: "src/private"}}};',
        "dependency-cruiser.options.exclude.path=src/private",
    ),
    (
        ".dependency-cruiser.cjs",
        'module.exports = {forbidden: [{name: "cycles", severity: "warn"}]};',
        "dependency-cruiser.forbidden.cycles.severity=warn",
    ),
    ("typos.toml", '[files]\nextend-exclude = ["vendor"]\n', "typos.files.extend-exclude=vendor"),
    ("_typos.toml", "[default]\ncheck-file = false\n", "typos.default.check-file=False"),
    (".hadolint.yaml", "ignored: [DL3008]\n", "hadolint.ignored=DL3008"),
    ("Dockerfile", "# hadolint ignore=DL3008\nRUN true\n", "hadolint.ignore=DL3008"),
]


@pytest.mark.parametrize(("path", "text", "found"), _PLANTS)
def test_extra_tool_settings_cannot_introduce_ignores(repo: Repo, path: str, text: str, found: str) -> None:
    _settings_base(repo, {"README.md": "x\n"})
    repo.write(path, text)
    code, said = _settings_judgment(repo, lock_it=True)
    assert code == 1
    assert _setting_key(found) in said


@pytest.mark.parametrize(
    "options",
    [
        '{exclude: {path: "node_modules"}}',
        '{exclude: {path: "(^|/)(dist|built)/"}}',
        '{doNotFollow: {path: "^node_modules/"}}',
        "{}",
    ],
)
def test_dependency_rule_logic_and_output_exclusions_are_not_settings_debt(options: str) -> None:
    text = 'module.exports = {forbidden: [{severity: "error", from: {pathNot: "src"}, to: {viaNot: "src"}}], options: ' + options + "};"
    assert setting_ignores.rules(".dependency-cruiser.cjs", text) == []


def test_dependency_global_include_only_is_settings_debt() -> None:
    assert setting_ignores.rules(".dependency-cruiser.cjs", 'module.exports = {options: {includeOnly: "src"}};') == [
        "setting:dependency-cruiser.options.includeOnly=src"
    ]


@pytest.mark.parametrize(("path", "text", "found"), _PLANTS)
def test_tool_settings_approval_is_exact_and_cannot_cover_another_file(repo: Repo, path: str, text: str, found: str) -> None:
    _settings_base(repo, {"README.md": "x\n"})
    repo.write(path, text)
    approval = (
        f'[[approval]]\nrule = "{_setting_key(found)}"\nfile = "{path}"\ncount = 1\nreason = "why"\n'
        'decided_by = "owner"\nconfirmed_on = 2026-12-20\n'
    )
    repo.write(_STATE, approval)
    assert _settings_judgment(repo)[0] == 0
    repo.write(_STATE, approval.replace(_setting_key(found), "setting:unrelated.entry=value"))
    assert _settings_judgment(repo)[0] == 1
    repo.write(_STATE, approval)
    repo.write(f"nested/{path}", text)
    assert _settings_judgment(repo)[0] == 1


@pytest.mark.parametrize(("path", "text", "found"), _PLANTS)
def test_tool_settings_follow_the_existing_freeze_and_shrink_contract(repo: Repo, path: str, text: str, found: str) -> None:
    _settings_base(repo, {path: text})
    assert _settings_judgment(repo, lock_it=True)[0] == 0
    assert _settings_judgment(repo)[0] == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.write(f"nested/{path}", text)
    assert _settings_judgment(repo, lock_it=True)[0] == 1
    (repo.root / f"nested/{path}").unlink()
    (repo.root / path).unlink()
    assert _settings_judgment(repo)[0] == 1
    assert _settings_judgment(repo, lock_it=True)[0] == 0


@pytest.mark.parametrize(("path", "text", "found"), _PLANTS)
def test_apply_freezes_only_historical_settings_without_an_existing_record(repo: Repo, path: str, text: str, found: str) -> None:
    _settings_base(repo, {path: text})
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    assert (repo.root / escape_ledger.SETTINGS.record).is_file()
    assert _settings_judgment(repo)[0] == 0
    repo.write(f"nested/{path}", text)
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    assert _settings_judgment(repo)[0] == 1


@pytest.mark.parametrize("existing", [False, True])
def test_plan_and_apply_show_every_frozen_setting_with_file_and_count(repo: Repo, *, existing: bool) -> None:
    files = {"knip.json": '{"ignore": ["old", "old", "another"]}'}
    if existing:
        files[escape_ledger.SETTINGS.record] = "{}"
    _settings_base(repo, files)
    before = (repo.root / escape_ledger.SETTINGS.record).read_text() if existing else None
    planned = apply.apply(repo.root, _ID, yes=False, env=repo.env)
    record = repo.root / escape_ledger.SETTINGS.record
    if existing:
        assert record.read_text() == before
    else:
        assert not record.exists()
    accepted = apply.apply(repo.root, _ID, yes=True, env=repo.env)
    for output in (planned.diff, accepted.diff):
        assert '"setting:knip.ignore=old knip.json": 2' in output
        assert '"setting:knip.ignore=another knip.json": 1' in output


@pytest.mark.parametrize(("path", "text", "found"), _PLANTS)
def test_a_frozen_settings_record_can_adopt_a_new_tools_historical_entries(repo: Repo, path: str, text: str, found: str) -> None:
    _settings_base(repo, {path: text, escape_ledger.SETTINGS.record: "{}\n"})
    code, said = _settings_judgment(repo, lock_it=True)
    assert code == 0, said
    assert _setting_key(found) in (repo.root / escape_ledger.SETTINGS.record).read_text()


def test_nonliteral_rule_predicates_do_not_hide_literal_global_settings() -> None:
    text = (
        'const X = "src"; module.exports = {forbidden: [{severity: "warn", from: {path: `^${X}`}, '
        'to: {path: X + "/"}}], options: {exclude: "src/private"}};'
    )
    assert setting_ignores.rules(".dependency-cruiser.cjs", text) == [
        "setting:dependency-cruiser.forbidden.0.severity=warn",
        "setting:dependency-cruiser.options.exclude=src/private",
    ]


@pytest.mark.parametrize("adopted", [False, True])
def test_apply_only_adopts_identical_base_entries_for_a_tool_once(repo: Repo, *, adopted: bool) -> None:
    record = {"setting:knip.ignore=old knip.json": 1} if adopted else {}

    _settings_base(repo, {"knip.json": '{"ignore": ["old"]}', escape_ledger.SETTINGS.record: json.dumps(record)})
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    assert _settings_judgment(repo)[0] == 0
    repo.write("knip.json", '{"ignore": ["old", "new"]}')
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    assert _settings_judgment(repo)[0] == 1


def test_unreadable_judged_setting_is_a_named_finding_and_apply_does_not_crash(repo: Repo) -> None:
    _settings_base(repo, {"README.md": "x"})
    repo.write("knip.js", "const X = getIgnores(); module.exports = {ignore: X};")
    code, said = _settings_judgment(repo)
    assert code != 0
    assert "knip.js" in said
    apply.apply(repo.root, _ID, yes=True, env=repo.env)


@pytest.mark.parametrize(
    ("body", "record"),
    [
        ('{"ignore": ["old", "second"]}', {"setting:knip.ignore=old knip.json": 1}),
        ('{"ignore": ["old"]}', {}),
    ],
)
def test_apply_refuses_tool_growth_and_entries_missing_from_the_base(repo: Repo, body: str, record: dict[str, int]) -> None:
    _settings_base(repo, {"knip.json": body, escape_ledger.SETTINGS.record: json.dumps(record)})
    if not record:
        repo.write("knip.json", '{"ignore": ["new"]}')
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    assert _settings_judgment(repo)[0] == 1


@pytest.mark.parametrize("text", ['[tool.codespell]\nskip = "old"\n', '[tool.ruff.lint.per-file-ignores]\n"old.py" = ["T201"]\n'])
def test_previously_judged_tools_do_not_gain_first_tool_adoption(repo: Repo, text: str) -> None:
    _settings_base(repo, {"pyproject.toml": text, escape_ledger.SETTINGS.record: "{}"})
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    assert _settings_judgment(repo)[0] == 1
