from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint.concerns.secrets.sops_tree import plain_json, plain_yaml
from blueprint.model import check, failing, not_applicable, not_checked, not_set_up, passing
from blueprint.sops_files import RULES_FILE, sops_files

if TYPE_CHECKING:
    from blueprint.model import Context, Finding

_NO_SOPS = "no sops files and no .sops.yaml: this repo seals no secrets"
_DOTENV_MAC = re.compile(r"^sops_mac=ENC\[", re.MULTILINE)
_TREE_KEY = re.compile(r'^sops:|"sops"\s*:', re.MULTILINE)
_DOTENV_META = re.compile(
    r"^sops_(version|mac|lastmodified|mac_only_encrypted|shamir_threshold"
    r"|(un)?encrypted_(suffix|regex|comment_regex)|\w+__list_\d+__map_\w+)="
)
_ENC = re.compile(r"ENC\[AES256_GCM,")
_PATH_REGEX = re.compile(r"^\s*-?\s*path_regex:\s*['\"]?(.+?)['\"]?\s*$", re.MULTILINE)


def _plain(text: str) -> list[str]:
    lines = (ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#") and not _DOTENV_META.match(ln))
    return [ln.split("=", 1)[0] for ln in lines if not re.match(r"[^=]+=(ENC\[|$)", ln)]


def _sealed(text: str) -> bool:
    if _DOTENV_MAC.search(text):
        return not _plain(text)
    if not (_TREE_KEY.search(text) and _ENC.search(text)):
        return False
    return not (plain_json(text) if text.lstrip().startswith("{") else plain_yaml(text))


@check("secrets.encrypted", "every sops file in git is encrypted: sops markers on every value, no plaintext line")
def encrypted(ctx: Context) -> Finding:
    files = sops_files(ctx)
    if files is None:
        return ctx.not_a_repository()
    if not files and ctx.read(RULES_FILE) is None:
        return not_applicable(_NO_SOPS)
    bad = [rel for rel in files if not _sealed(ctx.read(rel) or "")]
    if bad:
        return failing(
            f"not encrypted, or holding a plaintext value: {', '.join(bad)}",
            "`sops encrypt -i <file>`, then rotate what it held: the plaintext is in git history",
        )
    return passing(f"{len(files)} sops file{'s' if len(files) != 1 else ''}, every value ENC[...] with a MAC")


@check("secrets.rule-coverage", "every sops file matches a creation_rules path_regex in .sops.yaml")
def rule_coverage(ctx: Context) -> Finding:
    files = sops_files(ctx)
    if files is None:
        return ctx.not_a_repository()
    rules = ctx.read(RULES_FILE)
    if not files and rules is None:
        return not_applicable(_NO_SOPS)
    if rules is None:
        return not_set_up("sops files and no .sops.yaml", "add .sops.yaml with a creation_rules path_regex per secrets folder")
    regexes = _PATH_REGEX.findall(rules)
    if not regexes:
        return not_checked("no `path_regex:` line in .sops.yaml; rules written another way are not read")
    uncovered = [f for f in files if not any(re.search(r, f) for r in regexes)]
    if uncovered:
        return failing(f"no creation_rule matches: {', '.join(uncovered)}", "add a path_regex to .sops.yaml that matches each")
    return passing(f"{len(files)} sops file(s), each matched by one of {len(regexes)} rule(s)")
