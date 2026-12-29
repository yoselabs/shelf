from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from blueprint import config, config_at, escape_scan, hidden_files, protected, rendered_header
from blueprint.exception_help import ASK
from blueprint.exemption import day
from blueprint.model_walk import as_list, toml_table

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping
    from pathlib import Path

_TIMEOUT = 120
__all__ = ["ASK", "confirmation_token", "in_tree", "judge_commit"]
_NOT_IDENTITY = frozenset({"reason", "decided_by", "confirmed_on", "count", "expires", "until", "since", "adr", "said", "approved_claim"})
_NAMING = ("id", "rule", "name", "scope", "path", "file", "project")
_DEFAULTS = ("refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master")

Identity = tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Claim:
    count: int
    until: date
    proofs: frozenset[str] = frozenset()

    def plus(self, other: Claim) -> Claim:
        return Claim(self.count + other.count, max(self.until, other.until), self.proofs | other.proofs)

    def widest(self, other: Claim) -> Claim:
        return Claim(max(self.count, other.count), max(self.until, other.until), self.proofs | other.proofs)

    def covers(self, other: Claim) -> bool:
        return other.count <= self.count and other.until <= self.until

    def token(self, identity: Identity) -> str:
        return rendered_header.body_digest(json.dumps([identity, self.count, str(self.until)]))[:12]


def _git(repo: Path, *args: str) -> str | None:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT)
    return done.stdout.decode(errors="replace") if done.returncode == 0 else None  # lossy-ok: detect


def _claim_tables(value: object, where: str, renamed: Mapping[str, str]) -> Iterator[tuple[Identity, Claim]]:
    for item in as_list(value):
        yield from _claim_tables(item, where, renamed)
    table = toml_table(value)
    if table.get("decided_by") == "owner" and "confirmed_on" in table:
        fields = {k: v if isinstance(v, str) else repr(v) for k, v in table.items() if k not in _NOT_IDENTITY}
        if isinstance(file := table.get("file"), str):
            fields["file"] = renamed.get(file, file)
        if isinstance(scope := table.get("scope"), str):
            fields["scope"] = renamed.get(scope, scope)
        count = table.get("count")
        ends = day(table.get("expires", table.get("until"))) or date.max
        said = table.get("said")
        proof = table.get("approved_claim")
        proofs = frozenset({proof}) if isinstance(said, str) and said.strip() and isinstance(proof, str) else frozenset()
        yield (
            (("table", where), *sorted(fields.items())),
            Claim(
                count if isinstance(count, int) else 0,
                ends,
                proofs,
            ),
        )
    for key, item in table.items():
        yield from _claim_tables(item, f"{where}.{key}" if where else key, renamed)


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
        if moved := toml_table(toml_table(data, "tool").pop("blueprint", None)):
            data = {**data, **{k: v for k, v in moved.items() if k not in data}}
        for identity, claim in _claim_tables(data, "", renamed):
            found[identity] = found[identity].plus(claim) if identity in found else claim
    return found


def confirmation_token(files: Iterable[str], table: Mapping[str, object], where: str) -> str:
    normalized = where.removeprefix("tool.blueprint.")
    identity, _ = next(_claim_tables(dict(table), normalized, {}))
    claim = _claims(files, {})[identity]
    return claim.token(identity)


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


def _unheld(repo: Path, claims: Mapping[Identity, Claim], revs: Iterable[str]) -> list[str]:
    held: dict[Identity, Claim] = {}
    renamed: dict[str, str] = {}
    scopes = {value for identity in claims for key, value in identity if key == "scope"}
    revs = list(dict.fromkeys(revs))
    for rev in revs:
        moved = {old: new for new, old in escape_scan.renamed(repo, rev).items()}
        renamed.update(moved)
        renamed.update(_moved_scopes(repo, rev, moved, scopes))
    for rev in revs:
        for identity, claim in _claims(_texts(repo, rev), renamed).items():
            held[identity] = held[identity].widest(claim) if identity in held else claim
    out: list[str] = []
    for identity, claim in claims.items():
        if identity in held and held[identity].covers(claim):
            continue
        token = claim.token(identity)
        if token not in claim.proofs:
            fields = dict(identity)
            names = [f"`{fields[k]}`" for k in _NAMING if k in fields]
            record = " ".join((fields["table"], *names))
            out.append(
                f"{record} claims the owner's yes, new or wider than on the default branch; "
                f"needs said and approved_claim matching its current claim (yes-id {token})"
            )
    return out


def _moved_scopes(repo: Path, rev: str, moved: Mapping[str, str], scopes: set[str]) -> dict[str, str]:
    paths = escape_scan.filled_paths_at(repo, rev)
    candidates = {
        ("/".join(old.split("/")[:n]), "/".join(new.split("/")[: -len(old.split("/")) + n]))
        for old, new in moved.items()
        for n in range(1, len(old.split("/")))
        if new.endswith("/" + "/".join(old.split("/")[n:]))
    }
    found = {}
    for old, new in sorted(candidates):
        if new not in scopes:
            continue
        before = {p for p in paths if p.startswith(old + "/")}
        after = {new + p[len(old) :] for p in before}
        if (
            not (repo / old).exists()
            and all(moved.get(p) == new + p[len(old) :] for p in before)
            and after == set(config_at.files_under(repo, new, ("",)))
        ):
            found[old] = new
    return found


def in_tree(repo: Path) -> list[str]:
    claims = _claims(_working_texts(repo), {})
    if not claims:
        return []
    bases = [rev for rev in (protected.widest_base_of(repo), _default_tip(repo)) if rev]
    return _unheld(repo, claims, bases or _known(repo, "HEAD"))


def staged(repo: Path) -> list[str]:
    claims = _claims(_texts(repo, ""), {})
    if not claims:
        return []
    tip = _default_tip(repo)
    return _unheld(repo, claims, [*_known(repo, "HEAD", "MERGE_HEAD"), *([tip] if tip else [])])


def judge_commit(repo: Path) -> int:
    found = staged(repo)
    if not found:
        return 0
    sys.stderr.write("".join(f"owner's yes: {line}\n" for line in (*found, ASK)))
    return 1
