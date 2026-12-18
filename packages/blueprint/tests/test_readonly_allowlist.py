"""The shipped read-only command allowlist and its render into `permissions.allow` (shelf-nbmm.107)."""

from __future__ import annotations

import re

from blueprint.config import parse_state
from blueprint.readonly_allowlist import BASE, render_allow, render_permissions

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
