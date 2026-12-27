from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from blueprint import config, escape_scan, hidden_files, protected, rendered_header
from blueprint.exemption import day

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping
    from pathlib import Path

ENV = "BLUEPRINT_OWNER_YES"
ASK = (
    f"only the owner accepts it: they run the commit and `just check` with {ENV}=<yes-id>,<yes-id> in their own shell, "
    "or put the record on the default branch themselves; an agent never sets that variable, it gives the record without "
    '`decided_by = "owner"` and `confirmed_on` (no default branch here? `git fetch origin && git remote set-head origin -a`)'
)
_TIMEOUT = 120
_NOT_IDENTITY = frozenset({"reason", "decided_by", "confirmed_on", "count", "expires", "until", "since", "adr"})
_NAMING = ("id", "rule", "name", "scope", "path", "file", "project")
_DEFAULTS = ("refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master")

Identity = tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Claim:
    count: int
    until: date

    def plus(self, other: Claim) -> Claim:
        return Claim(self.count + other.count, max(self.until, other.until))

    def widest(self, other: Claim) -> Claim:
        return Claim(max(self.count, other.count), max(self.until, other.until))

    def covers(self, other: Claim) -> bool:
        return other.count <= self.count and other.until <= self.until


def _git(repo: Path, *args: str) -> str | None:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT)
    return done.stdout.decode(errors="replace") if done.returncode == 0 else None  # lossy-ok: detect


def _claim_tables(value: object, where: str, renamed: Mapping[str, str]) -> Iterator[tuple[Identity, Claim]]:
    if isinstance(value, list):
        for item in value:
            yield from _claim_tables(item, where, renamed)
        return
    if not isinstance(value, dict):
        return
    if value.get("decided_by") == "owner" and "confirmed_on" in value:
        fields = {k: v if isinstance(v, str) else repr(v) for k, v in value.items() if k not in _NOT_IDENTITY}
        if isinstance(file := value.get("file"), str):
            fields["file"] = renamed.get(file, file)
        count = value.get("count")
        ends = day(value.get("expires", value.get("until"))) or date.max
        yield (("table", where), *sorted(fields.items())), Claim(count if isinstance(count, int) else 0, ends)
    for key, item in value.items():
        yield from _claim_tables(item, f"{where}.{key}" if where else str(key), renamed)


def _record_data(text: str) -> dict[str, object] | tomllib.TOMLDecodeError:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        return exc


def _claims(files: Iterable[str], renamed: Mapping[str, str]) -> dict[Identity, Claim]:
    found: dict[Identity, Claim] = {}
    for text in files:
        data = _record_data(text)
        if isinstance(data, tomllib.TOMLDecodeError):
            continue
        tool = data.get("tool")
        if isinstance(tool, dict) and isinstance(moved := tool.pop("blueprint", None), dict):
            data = {**data, **{k: v for k, v in moved.items() if k not in data}}
        for identity, claim in _claim_tables(data, "", renamed):
            found[identity] = found[identity].plus(claim) if identity in found else claim
    return found


def _paths(repo: Path) -> list[str]:
    manifest = config.manifest(repo).relative_to(repo).as_posix()
    return list(dict.fromkeys((*config.STATE_FILES, hidden_files.ALLOW_FILE, config.manifest(repo).name, manifest)))


def _texts(repo: Path, rev: str) -> Iterator[str]:
    for _, data in escape_scan.blobs(repo, rev, _paths(repo)):
        yield data.decode(errors="replace")  # lossy-ok: detect


def _working_texts(repo: Path) -> Iterator[str]:
    for name in _paths(repo):
        if (path := repo / name).is_file():
            yield path.read_text(encoding="utf-8", errors="replace")  # lossy-ok: detect


def _default_tip(repo: Path) -> str | None:
    listed = _git(repo, "for-each-ref", "--format=%(refname)", *_DEFAULTS)
    return listed.split()[0] if listed else None


def _known(repo: Path, *revs: str) -> list[str]:
    return [rev for rev in revs if _git(repo, "rev-parse", "--verify", "-q", rev)]


def _unheld(repo: Path, claims: Mapping[Identity, Claim], revs: Iterable[str], env: Mapping[str, str]) -> list[str]:
    held: dict[Identity, Claim] = {}
    renamed: dict[str, str] = {}
    revs = list(dict.fromkeys(revs))
    for rev in revs:
        renamed.update({old: new for new, old in escape_scan.renamed(repo, rev).items()})
    for rev in revs:
        for identity, claim in _claims(_texts(repo, rev), renamed).items():
            held[identity] = held[identity].widest(claim) if identity in held else claim
    accepted = {token.strip() for token in env.get(ENV, "").split(",")}
    out: list[str] = []
    for identity, claim in claims.items():
        if identity in held and held[identity].covers(claim):
            continue
        token = rendered_header.body_digest(json.dumps([identity, claim.count, str(claim.until)]))[:12]
        if token not in accepted:
            fields = dict(identity)
            names = [f"`{fields[k]}`" for k in _NAMING if k in fields]
            record = " ".join((fields["table"], *names))
            out.append(f"{record} claims the owner's yes, new or wider than on the default branch (yes-id {token})")
    return out


def in_tree(repo: Path, env: Mapping[str, str]) -> list[str]:
    claims = _claims(_working_texts(repo), {})
    if not claims:
        return []
    bases = [rev for rev in (protected.widest_base_of(repo), _default_tip(repo)) if rev]
    return _unheld(repo, claims, bases or _known(repo, "HEAD"), env)


def staged(repo: Path, env: Mapping[str, str]) -> list[str]:
    claims = _claims(_texts(repo, ""), {})
    if not claims:
        return []
    tip = _default_tip(repo)
    return _unheld(repo, claims, [*_known(repo, "HEAD", "MERGE_HEAD"), *([tip] if tip else [])], env)


def judge_commit(repo: Path, env: Mapping[str, str]) -> int:
    found = staged(repo, env)
    if not found:
        return 0
    sys.stderr.write("".join(f"owner's yes: {line}\n" for line in (*found, ASK)))
    return 1
