from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.stacks import inline_escapes
from blueprint.model import Context, Profile, Verdict
from blueprint.tools import setting_extra, setting_ignores

from blueprint import apply, escape_ledger, setting_scan

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ID = "stack.inline-escapes"
_STATE = ".config/blueprint.toml"
_TODAY = date(2026, 12, 25)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Dockerfile", True),
        ("Dockerfile.server", True),
        ("server.Dockerfile", True),
        ("Dockerfile.dockerignore", False),
        ("Dockerfile.server.dockerignore", False),
        ("server.Dockerfile.dockerignore", False),
    ],
)
def test_only_dockerfiles_carry_hadolint_suppression_settings(repo: Repo, name: str, *, expected: bool) -> None:
    repo.write(name, "# hadolint ignore=DL3008\n")
    repo.git("add", "-A")
    assert bool(setting_scan.read(repo.root)) is expected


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
    assert [rule for rule in setting_ignores.rules(".dependency-cruiser.cjs", text) if isinstance(rule, str)] == [
        "setting:dependency-cruiser.forbidden.0.severity=warn",
        "setting:dependency-cruiser.options.exclude=src/private",
    ]


def test_computed_rule_names_do_not_turn_into_dataclass_representations() -> None:
    text = 'module.exports = {forbidden: [{name: ruleName(), severity: "warn"}]};'
    found = setting_ignores.rules(".dependency-cruiser.cjs", text)
    assert [rule for rule in found if isinstance(rule, str)] == ["setting:dependency-cruiser.forbidden.0.severity=warn"]


@pytest.mark.parametrize("adopted", [False, True])
def test_apply_only_adopts_identical_base_entries_for_a_tool_once(repo: Repo, *, adopted: bool) -> None:
    record = {"setting:knip.ignore=old knip.json": 1} if adopted else {}

    _settings_base(repo, {"knip.json": '{"ignore": ["old"]}', escape_ledger.SETTINGS.record: json.dumps(record)})
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    assert _settings_judgment(repo)[0] == 0
    repo.write("knip.json", '{"ignore": ["old", "new"]}')
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    assert _settings_judgment(repo)[0] == 1


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("knip.js", "module.exports = {ignore: a.b.b.b.b.b.b.b.b};"),
        ("knip.js", "module.exports = {ignore: [getIgnores()]};"),
        ("knip.js", "module.exports = {rules: {unused: severity()}};"),
        (".dependency-cruiser.cjs", "module.exports = {options: getOptions()};"),
        (".dependency-cruiser.cjs", "module.exports = {forbidden: [{severity: getSeverity()}]};"),
        (".dependency-cruiser.cjs", "module.exports = {forbidden: [...slices.slice(1).map(x => x)]};"),
        ("knip.js", "export default makeConfig();"),
        ("knip.js", "export default {...config};"),
    ],
)
def test_sensitive_code_requires_a_record_or_approval(repo: Repo, path: str, text: str) -> None:
    _settings_base(repo, {"README.md": "x"})
    repo.write(path, text)
    code, said = _settings_judgment(repo)
    if "slices.slice" in text:
        assert code == 0, said
        assert "not read" in said
        return
    assert code == 1, said
    assert path in said
    assert "code" in said
    finding = inline_escapes.judge(Context(repo.root, Profile("library", (), (), (), None), env=repo.env, today=_TODAY))
    assert finding.verdict == Verdict.FAILING
    assert path in finding.evidence
    assert "blueprint exception add approval" in finding.remediation
    apply.apply(repo.root, _ID, yes=True, env=repo.env)


@pytest.mark.parametrize("expression", ["a" + ".b" * 8, "a" + ".b" * 10_000, "'src/' + path()", '["src"].map(x=>x)'])
def test_expression_retains_raw_tokens_instead_of_repeated_dataclass_representations(expression: str) -> None:
    found = list(setting_extra.entries(".dependency-cruiser.cjs", "{ options: { x: " + expression + " } };"))
    assert len(found) == 1
    key, value = found[0]
    assert key == "dependency-cruiser.options.x"
    assert not isinstance(value, str)
    assert value.expression == expression.replace(" ", "")


def test_code_settings_do_not_hide_literal_ignores_in_the_same_file(repo: Repo) -> None:
    _settings_base(repo, {"README.md": "x"})
    repo.write("knip.js", 'module.exports = {ignore: [getIgnores(), "private.ts"]};')
    code, said = _settings_judgment(repo)
    assert code == 1
    assert "setting:knip.ignore=private.ts" in said
    assert "code:" in said
    finding = inline_escapes.judge(Context(repo.root, Profile("library", (), (), (), None), env=repo.env, today=_TODAY))
    assert finding.verdict == Verdict.FAILING
    assert "code:" in finding.evidence


def test_replacing_a_recorded_literal_ignore_with_a_call_fails(repo: Repo) -> None:
    _settings_base(repo, {"knip.js": 'module.exports = {ignore: ["old"]};'})
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    repo.write("knip.js", "module.exports = {ignore: getIgnores()};")
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    assert _settings_judgment(repo)[0] == 1


@pytest.mark.parametrize("adopted", [False, True])
def test_upgrade_records_only_identical_historical_code(repo: Repo, *, adopted: bool) -> None:
    record = {"setting:knip.ignore=old knip.js": 1} if adopted else {}
    _settings_base(
        repo,
        {
            "knip.js": 'module.exports = {ignore: ["old", existing()]};',
            escape_ledger.SETTINGS.record: json.dumps(record),
        },
    )
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    assert _settings_judgment(repo)[0] == 0
    repo.write("knip.js", 'module.exports = {ignore: ["old", changed()]};')
    apply.apply(repo.root, _ID, yes=True, env=repo.env)
    assert _settings_judgment(repo)[0] == 1


@pytest.mark.parametrize(
    ("tool", "body"),
    [
        ("knip", "ignore: code()"),
        ("knip", "ignoreDependencies: [code()]"),
        ("knip", "exclude: {nested: code()}"),
        ("knip", "include: code()"),
        ("knip", "rules: code()"),
        ("knip", "rules: {unused: code()}"),
        ("knip", "options: code()"),
        ("knip", "severity: code()"),
        ("knip", "forbidden: code()"),
        ("knip", "allowed: code()"),
        ("knip", "required: code()"),
        ("dependency-cruiser", "options: code()"),
        ("dependency-cruiser", "options: {exclude: code()}"),
        ("dependency-cruiser", "options: {exclude: {path: code()}}"),
        ("dependency-cruiser", "options: {doNotFollow: code()}"),
        ("dependency-cruiser", "options: {includeOnly: code()}"),
        ("dependency-cruiser", "forbidden: code()"),
        ("dependency-cruiser", "allowed: code()"),
        ("dependency-cruiser", "required: code()"),
        ("dependency-cruiser", "forbidden: [{severity: code()}]"),
        ("dependency-cruiser", "forbidden: [{to: {pathNot: code()}}]"),
        ("dependency-cruiser", "...code()"),
    ],
)
def test_previously_refused_code_is_always_a_settings_finding(tool: str, body: str) -> None:
    name = "knip.js" if tool == "knip" else ".dependency-cruiser.cjs"
    found = setting_ignores.rules(name, "module.exports = {" + body + "};")
    assert any(isinstance(rule, str) and "=code:" in rule for rule in found)


def test_generated_rule_list_and_template_paths_are_not_read(repo: Repo) -> None:
    _settings_base(repo, {"README.md": "x"})
    repo.write(
        ".dependency-cruiser.cjs",
        """module.exports = {forbidden: [
        ...slices.slice(1).map((slice, n) => ({name: `${slice}-uses-below`, severity: "error",
        from: {path: `^backend/src/${slice}/`},
        to: {path: `^backend/src/(${[...slices.slice(0, n + 1), "scanner"].join("|")})[/.]`}})),
        {severity: "error", from: {path: `^${root}/`}}
    ]};""",
    )
    code, said = _settings_judgment(repo)
    assert code == 0, said
    assert "not read" in said


@pytest.mark.parametrize("section", ["forbidden", "allowed", "required"])
def test_generated_rules_pass_with_evidence_and_a_run_notice(repo: Repo, section: str) -> None:
    _settings_base(repo, {"README.md": "x"})
    repo.write(".dependency-cruiser.cjs", f'module.exports = {{{section}: [{{severity: "error"}}, ...slices.map(x => x)]}};')
    ctx = Context(repo.root, Profile("library", (), (), (), None), env=repo.env, today=_TODAY)
    finding = inline_escapes.judge(ctx)
    note = f".dependency-cruiser.cjs: not read dependency-cruiser.{section}.@item: code cannot be read as a plain value"
    assert (finding.verdict, ctx.notices) == (Verdict.PASSING, [f"{_ID}: {note}"])
    assert note in finding.evidence


@pytest.mark.parametrize("generated", [False, True])
@pytest.mark.parametrize(
    ("path", "body", "key"),
    [
        (
            ".dependency-cruiser.cjs",
            'forbidden: [{severity: "error", from: {path: `^${root}/`}}]',
            "dependency-cruiser.forbidden.0.from.path",
        ),
        (".dependency-cruiser.cjs", "other: [code()]", "dependency-cruiser.other.@item"),
        ("knip.js", "unrelated: code()", "knip.unrelated"),
    ],
)
def test_other_unread_code_keeps_the_row_not_checked(repo: Repo, path: str, body: str, key: str, *, generated: bool) -> None:
    _settings_base(repo, {"README.md": "x"})
    if generated:
        repo.write(".dependency-cruiser.cjs", "module.exports = {allowed: [...slices.map(x => x)]};")
        if path == ".dependency-cruiser.cjs":
            body += ", allowed: [...slices.map(x => x)]"
    repo.write(path, "module.exports = {" + body + "};")
    ctx = Context(repo.root, Profile("library", (), (), (), None), env=repo.env, today=_TODAY)
    finding = inline_escapes.judge(ctx)
    assert finding.verdict == Verdict.NOT_CHECKED
    assert f"not read {key}:" in finding.evidence
    if generated:
        assert "not read dependency-cruiser.allowed.@item:" in finding.evidence


@pytest.mark.parametrize("body", ['forbidden: [{severity: "warn"}, ...slices.map(x => x)]', "forbidden: code()"])
def test_generated_rules_do_not_excuse_sensitive_settings(repo: Repo, body: str) -> None:
    _settings_base(repo, {"README.md": "x"})
    repo.write(".dependency-cruiser.cjs", "module.exports = {" + body + ", allowed: [...slices.map(x => x)]};")
    ctx = Context(repo.root, Profile("library", (), (), (), None), env=repo.env, today=_TODAY)
    finding = inline_escapes.judge(ctx)
    assert finding.verdict == Verdict.FAILING
    assert "not read dependency-cruiser.allowed.@item:" in finding.evidence
    assert "setting:dependency-cruiser.forbidden" in finding.evidence


_GONE_APPROVAL = (
    '[[approval]]\nrule = "setting:knip.ignore=gone"\nfile = "knip.json"\ncount = 1\nreason = "why"\n'
    'decided_by = "owner"\nconfirmed_on = 2026-12-20\n'
)


@pytest.mark.parametrize(
    ("path", "text"),
    [
        (escape_ledger.SETTINGS.record, '{"setting:knip.ignore=gone knip.json": 1}'),
        (
            _STATE,
            _GONE_APPROVAL,
        ),
    ],
)
def test_record_and_approval_problems_keep_all_unread_notes(repo: Repo, path: str, text: str) -> None:
    _settings_base(repo, {"README.md": "x"})
    repo.write(path, text)
    repo.write(
        ".dependency-cruiser.cjs",
        'module.exports = {forbidden: [...slices.map(x => x), {severity: "error", from: {path: `^${root}/`}}]};',
    )
    ctx = Context(repo.root, Profile("library", (), (), (), None), env=repo.env, today=_TODAY)
    finding = inline_escapes.judge(ctx)
    assert finding.verdict == Verdict.FAILING
    assert "setting:knip.ignore=gone" in finding.evidence
    assert "not read dependency-cruiser.forbidden.@item:" in finding.evidence
    assert "not read dependency-cruiser.forbidden.1.from.path:" in finding.evidence


def test_owner_can_approve_an_exact_code_setting(repo: Repo) -> None:
    _settings_base(repo, {"README.md": "x"})
    body = "module.exports = {ignore: code()};"
    repo.write("knip.js", body)
    rule = setting_ignores.rules("knip.js", body)[0]
    repo.write(
        _STATE,
        f'[[approval]]\nrule = "{rule}"\nfile = "knip.js"\ncount = 1\nreason = "agreed"\ndecided_by = "owner"\nconfirmed_on = 2026-12-20\n',
    )
    assert _settings_judgment(repo)[0] == 0
    repo.write("knip.js", body.replace("code()", "changed()"))
    assert _settings_judgment(repo)[0] == 1


@pytest.mark.parametrize("path", ["knip.js", "knip.json"])
def test_duplicate_literal_properties_still_fail(repo: Repo, path: str) -> None:
    _settings_base(repo, {"README.md": "x"})
    repo.write(path, '{"ignore": ["first"], "ignore": ["second"]}')
    code, said = _settings_judgment(repo)
    assert code == 2
    assert "unique literal properties" in said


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
