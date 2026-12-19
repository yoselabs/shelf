"""The shipped read-only command allowlist and its render into `permissions.allow` (shelf-nbmm.107)."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

from blueprint import apply, status
from blueprint.config import parse_state
from blueprint.model import Verdict
from blueprint.readonly_allowlist import BASE, render_allow, render_permissions
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "agents.read-only-allowlist"
_SETTINGS = ".claude/settings.json"

# Verbs that change state: none may ever enter the base. A rule is `Bash(<command prefix>:*)`.
_MUTATING = frozenset(
    {
        "rm", "mv", "cp", "touch", "mkdir", "rmdir", "chmod", "chown", "tee", "dd", "sed", "kill", "curl", "wget", "sh", "bash", "eval",
        "add", "commit", "push", "pull", "fetch", "checkout", "switch", "reset", "restore", "clean", "merge", "rebase", "stash",
        "apply", "cherry-pick", "revert", "tag", "branch", "init", "clone", "update", "create", "close", "delete", "edit", "claim",
        "sync", "install", "uninstall", "run", "remember", "prime", "config", "set", "remove", "write",
    }
)  # fmt: skip


def _words(rule: str) -> list[str]:
    match = re.fullmatch(r"Bash\((.+?)(?::\*)?\)", rule)
    assert match, f"not a Bash rule: {rule}"
    return match.group(1).split()


def test_base_is_nonempty_unique_and_bash_rules() -> None:
    assert BASE
    assert len(set(BASE)) == len(BASE)
    for rule in BASE:
        _words(rule)


def test_no_mutating_verb_in_base() -> None:
    for rule in BASE:
        hit = _MUTATING & set(_words(rule))
        assert not hit, f"{rule} carries mutating verb(s) {sorted(hit)}"


def test_no_shell_write_syntax_in_base() -> None:
    for rule in BASE:
        assert not re.search(r"[>|;&`$]", rule), rule


def test_a_mutating_verb_would_be_caught() -> None:
    assert _MUTATING & set(_words("Bash(git push:*)"))


def test_allow_is_base_plus_additions_in_order() -> None:
    assert render_allow(()) == list(BASE)
    assert render_allow(("Bash(just check:*)",)) == [*BASE, "Bash(just check:*)"]


def test_addition_already_in_base_is_not_duplicated() -> None:
    assert render_allow((BASE[0], "Bash(x:*)")) == [*BASE, "Bash(x:*)"]


def test_permissions_json_shape() -> None:
    assert render_permissions(("Bash(x:*)",)) == {"permissions": {"allow": [*BASE, "Bash(x:*)"]}}


def test_additions_come_from_blueprint_toml_settings() -> None:
    state, unknown = parse_state({"settings": {"allow": ["Bash(just check:*)"]}})
    assert unknown == []
    assert render_allow(state.settings.allow) == [*BASE, "Bash(just check:*)"]


def _verdict(repo: Repo) -> Verdict:
    return {r.id: r.verdict for r in run(repo.root, concern="agents", env=repo.env).rows}[_ROW]


def _allow(repo: Repo) -> list[str]:
    return [str(rule) for rule in json.loads((repo.root / _SETTINGS).read_text())["permissions"]["allow"]]


def test_a_repo_with_no_agent_settings_and_no_additions_is_not_asked_for_the_allowlist(repo: Repo) -> None:
    assert _verdict(repo) is Verdict.NOT_APPLICABLE


def test_settings_missing_a_base_rule_fail_and_apply_adds_only_the_missing_rules(repo: Repo) -> None:
    repo.write(_SETTINGS, json.dumps({"permissions": {"allow": ["Bash(ls:*)", "Bash(just check:*)"]}, "env": {"A": "1"}}))
    repo.commit()
    assert _verdict(repo) is Verdict.NOT_SET_UP
    done = apply.apply(repo.root, _ROW, yes=True, env=repo.env)
    assert done.applied
    assert "+" in done.diff
    assert _allow(repo) == ["Bash(ls:*)", "Bash(just check:*)", *(r for r in BASE if r != "Bash(ls:*)")]
    assert json.loads((repo.root / _SETTINGS).read_text())["env"] == {"A": "1"}
    assert _verdict(repo) is Verdict.PASSING


def test_rendered_allow_is_the_base_plus_the_repos_additions(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", '[settings]\nallow = ["Bash(just check:*)"]\n')
    repo.commit()
    assert _verdict(repo) is Verdict.NOT_SET_UP
    apply.apply(repo.root, _ROW, yes=True, env=repo.env)
    assert _allow(repo) == [*BASE, "Bash(just check:*)"]
    assert _verdict(repo) is Verdict.PASSING


def test_applying_twice_changes_nothing_the_second_time(repo: Repo) -> None:
    repo.write(_SETTINGS, "{}\n")
    repo.commit()
    apply.apply(repo.root, _ROW, yes=True, env=repo.env)
    first = (repo.root / _SETTINGS).read_text()
    again = apply.apply(repo.root, _ROW, yes=True, env=repo.env)
    assert not again.applied
    assert (repo.root / _SETTINGS).read_text() == first


def test_the_plan_lists_the_allowlist_item_with_its_diff(repo: Repo) -> None:
    repo.write(_SETTINGS, "{}\n")
    repo.commit()
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    found = status.build(repo.root, repo.env, planned.run, planned.fixable)
    diffs = dict(found.diffs)
    assert _ROW in diffs
    assert "Bash(git status:*)" in diffs[_ROW]


def test_a_settings_file_that_is_not_an_object_is_left_to_its_owner(repo: Repo) -> None:
    repo.write(_SETTINGS, "[]\n")
    repo.commit()
    assert _verdict(repo) is Verdict.FAILING
    assert not apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied


def test_a_settings_file_born_from_the_workspace_hook_already_carries_the_allowlist(repo: Repo) -> None:
    repo.write(".config/mise.toml", "[tools]\n")
    repo.commit()
    apply.apply(repo.root, "agents.workspace-init-hook", yes=True, env=repo.env)
    assert _allow(repo) == list(BASE)
    assert _verdict(repo) is Verdict.PASSING


def test_invalid_json_in_the_settings_file_fails_the_row_with_the_parse_error(repo: Repo) -> None:
    repo.write(_SETTINGS, "{not json")
    repo.commit()
    assert _verdict(repo) is Verdict.FAILING
