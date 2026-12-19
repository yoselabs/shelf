"""The permissions computed from the tool manifest and their render into the settings file (shelf-nbmm.107, .154)."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

from blueprint import apply, status, tool_manifest
from blueprint.config import parse_state
from blueprint.model import Verdict
from blueprint.readonly_allowlist import render_allow, render_deny, render_permissions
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


BASE = tuple(render_allow((), ()))

# What PR 528 / 509 typed by hand: the manifest must reproduce exactly these ten as the read class of git, ls, rg, bd and just.
_TYPED_BY_HAND = (
    "Bash(git status:*)",
    "Bash(git log:*)",
    "Bash(git diff:*)",
    "Bash(git show:*)",
    "Bash(ls:*)",
    "Bash(rg:*)",
    "Bash(bd list:*)",
    "Bash(bd show:*)",
    "Bash(bd ready:*)",
    "Bash(just --list:*)",
)


def test_the_manifest_reproduces_the_ten_typed_rules_exactly() -> None:
    assert BASE == _TYPED_BY_HAND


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


def test_only_the_read_class_is_allowed_whatever_the_stack() -> None:
    allowed = set(render_allow(("python", "node"), ()))
    for tool in tool_manifest.tools():
        for rule in tool.rules:
            if rule.tool_class is not tool_manifest.ToolClass.READ:
                assert not allowed & set(rule.covers()), f"{tool.command} {rule.tool_class.value} is auto-allowed"


def test_write_local_network_and_destructive_calls_never_reach_allow() -> None:
    allowed = render_allow(("python",), ())
    for pushed in ("Bash(git push:*)", "Bash(git commit:*)", "Bash(uv sync:*)", "Bash(git reset --hard:*)", "Bash(bd create:*)"):
        assert pushed not in allowed


def test_a_tool_of_another_stack_is_not_computed_in() -> None:
    node_tool = tool_manifest.Tool("fake", ("node",), (tool_manifest.Rule("fake", tool_manifest.ToolClass.READ, ("",), (), ()),))
    assert not tool_manifest._reached(node_tool, ("python",))
    assert tool_manifest._reached(node_tool, ("node",))


def test_destructive_calls_are_denied() -> None:
    deny = render_deny(())
    assert "Bash(git reset --hard:*)" in deny
    assert "Bash(git push --force:*)" in deny


def test_git_diff_is_read_but_never_with_output() -> None:
    assert "Bash(git diff:*)" in render_allow((), ())
    assert "Bash(git diff *--output*)" in render_deny(())


def test_ruff_fix_is_write_local_and_never_allowed() -> None:
    ruff = next(tool for tool in tool_manifest.tools() if tool.command == "ruff")
    classes = {rule.tool_class for rule in ruff.rules}
    assert classes == {tool_manifest.ToolClass.WRITE_LOCAL}
    assert not any("ruff" in rule for rule in render_allow(("python",), ()))


def test_secret_paths_are_denied_for_the_read_tool_and_every_read_command() -> None:
    deny = render_deny(())
    assert "Read(**/.env*)" in deny
    assert "Read(~/.ssh/**)" in deny
    for command in ("git", "ls", "rg", "bd", "just"):
        assert f"Bash({command} *.env*)" in deny
        assert f"Bash({command} *.ssh*)" in deny


def test_a_command_with_no_read_rule_gets_no_secret_deny() -> None:
    assert not any(rule.startswith("Bash(ruff *.env") for rule in render_deny(("python",)))


def test_the_computation_is_deterministic() -> None:
    assert render_deny(("python",)) == render_deny(("python",))
    assert render_allow(("python",), ()) == render_allow(("python",), ())


def test_widened_is_true_only_for_a_non_read_manifest_call() -> None:
    assert tool_manifest.widened("Bash(git push:*)")
    assert not tool_manifest.widened("Bash(git status:*)")
    assert not tool_manifest.widened("Bash(unknown tool:*)")


def test_allow_is_base_plus_additions_in_order() -> None:
    assert render_allow((), ()) == list(BASE)
    assert render_allow((), ("Bash(just check:*)",)) == [*BASE, "Bash(just check:*)"]


def test_addition_already_in_base_is_not_duplicated() -> None:
    assert render_allow((), (BASE[0], "Bash(x:*)")) == [*BASE, "Bash(x:*)"]


def test_permissions_json_shape() -> None:
    assert render_permissions((), ("Bash(x:*)",)) == {"permissions": {"allow": [*BASE, "Bash(x:*)"], "deny": render_deny(())}}


def test_additions_come_from_blueprint_toml_settings() -> None:
    state, unknown = parse_state({"settings": {"allow": ["Bash(just check:*)"]}})
    assert unknown == []
    assert render_allow((), state.settings.allow) == [*BASE, "Bash(just check:*)"]


def _verdict(repo: Repo) -> Verdict:
    return {r.id: r.verdict for r in run(repo.root, concern="agents", env=repo.env).rows}[_ROW]


def _allow(repo: Repo) -> list[str]:
    return [str(rule) for rule in json.loads((repo.root / _SETTINGS).read_text())["permissions"]["allow"]]


def _deny(repo: Repo) -> list[str]:
    return [str(rule) for rule in json.loads((repo.root / _SETTINGS).read_text())["permissions"]["deny"]]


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
    assert _deny(repo) == render_deny(())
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


def test_a_file_missing_a_computed_deny_rule_drifts_and_apply_adds_it(repo: Repo) -> None:
    repo.write(_SETTINGS, json.dumps({"permissions": {"allow": list(BASE), "deny": ["Read(mine)"]}}))
    repo.commit()
    assert _verdict(repo) is Verdict.NOT_SET_UP
    apply.apply(repo.root, _ROW, yes=True, env=repo.env)
    assert _deny(repo) == ["Read(mine)", *render_deny(())]
    assert _verdict(repo) is Verdict.PASSING


def test_a_hand_widened_allowlist_fails_for_the_owner_and_apply_leaves_it(repo: Repo) -> None:
    repo.write(_SETTINGS, json.dumps({"permissions": {"allow": [*BASE, "Bash(git push:*)"], "deny": render_deny(())}}))
    repo.commit()
    assert _verdict(repo) is Verdict.FAILING
    assert not apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied


def test_the_plan_diff_carries_the_computed_deny_rules(repo: Repo) -> None:
    repo.write(_SETTINGS, "{}\n")
    repo.commit()
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    found = status.build(repo.root, repo.env, planned.run, planned.fixable)
    assert "Bash(git diff *--output*)" in dict(found.diffs)[_ROW]
