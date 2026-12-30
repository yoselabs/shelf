from __future__ import annotations

import codecs
import importlib.metadata
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, NotRequired, TypedDict

from blueprint import approvals, code_files, comment_directives, comment_frozen, config, floor, schema_types

if TYPE_CHECKING:
    import re
    from collections.abc import Iterator, Sequence
    from datetime import date

RULES = Path(__file__).resolve().parent / "ast_rules"
APPROVAL_PREFIX = "ban:"
_RENDERED = ".config/blueprint/"
_BATCH = 400
_TIMEOUT = 600.0
_SILENCE = "ast-grep-ignore"
_REGISTERING = frozenset(
    {"py-cli-needs-help", "py-tool-needs-description", "py-group-needs-description", "py-commands-need-docs", "py-applies-needs-text"}
)
_DOCSTRING_RULES = frozenset({"py-no-docstring", "py-no-docstring-sole"})
_SCHEMA = (
    "py-schema-docstring",
    (
        "an Enum, dataclass or TypedDict docstring is published in a schema that has the type: where one does, move the text to "
        "`Field(description=)` on each field of this type, then delete the docstring by hand. `--fix` never removes it."
    ),
)
_SHOWN = 40
_COMMENT_RULES = ("no-comment", "directive-prose")
_PROSE = "A tool directive must be bare. Cut the trailing prose and keep the directive."


class _Offsets(TypedDict):
    start: int
    end: int


class _Position(TypedDict):
    line: int


class _Range(TypedDict):
    byteOffset: _Offsets
    start: _Position


class _Match(TypedDict):
    file: str
    range: _Range
    text: str
    ruleId: NotRequired[str]
    message: NotRequired[str]
    replacement: NotRequired[str]


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    rule: str
    message: str
    start: int
    end: int
    replacement: str | None


def _listed(repo: Path) -> list[str]:
    done = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=repo,
        capture_output=True,
        check=False,
        timeout=_TIMEOUT,
    )
    if done.returncode:
        message = "git cannot list the files of this repository"
        raise ValueError(message)
    return sorted({n for n in done.stdout.decode(errors="surrogateescape").split("\0") if n})


def _file_language(repo: Path, rel: str) -> str | None:
    path = repo / rel
    if not path.is_file() or path.is_symlink():
        return None
    suffix = PurePosixPath(rel).suffix.lower()
    if suffix:
        return comment_directives.RULES.suffixes.get(suffix)
    with path.open("rb") as handle:
        first = handle.readline(200)
    return next((language for pattern, language in comment_directives.RULES.shebangs if pattern.match(first)), None)


def _generated(repo: Path) -> tuple[str, ...]:
    if not config.manifest(repo).is_file():
        return ()
    return tuple(o.rstrip("/") for g in config.tool(repo)[0].gate.generated for o in g.outputs)


def code(repo: Path, files: Sequence[str] | None = None) -> dict[str, str]:
    made = (*_generated(repo), *code_files.built(repo))
    skipped = floor.fixtures(repo, approvals.local_today())
    out: dict[str, str] = {}
    for rel in _listed(repo) if files is None else files:
        if rel.startswith(_RENDERED) or floor.under(rel, made) or floor.under(rel, skipped):
            continue
        language = _file_language(repo, rel)
        if language is not None:
            out[rel] = language
    return out


def _ast_grep() -> str:
    for file in importlib.metadata.files("ast-grep-cli") or []:
        if file.name == "ast-grep":
            return str(Path(str(file.locate())).resolve())
    message = "the installed ast-grep-cli package lists no ast-grep program"
    raise ValueError(message)


def _argument_batches(names: list[str]) -> Iterator[list[str]]:
    for at in range(0, len(names), _BATCH):
        yield names[at : at + _BATCH]


def _json(repo: Path, argv: list[str]) -> list[_Match]:
    done = subprocess.run(argv, cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT)
    text = done.stdout.decode(errors="surrogateescape")
    if done.returncode not in {0, 1} or b"warning" in done.stderr.lower():
        message = f"ast-grep failed: {done.stderr.decode(errors='replace').strip() or done.returncode}"  # lossy-ok: display
        raise ValueError(message)
    return [json.loads(line) for line in text.splitlines() if line]


def _hit(found: _Match, rule: str, message: str) -> Hit:
    offsets = found["range"]["byteOffset"]
    return Hit(
        found["file"],
        found["range"]["start"]["line"] + 1,
        rule,
        message,
        offsets["start"],
        offsets["end"],
        comment_directives.bare(found["text"]) if rule.endswith("directive-prose") else found.get("replacement"),
    )


def _sgconfig(targets: dict[str, str]) -> str:
    nameless = {PurePosixPath(n).name: language for n, language in targets.items() if not PurePosixPath(n).suffix}
    globs = ""
    suffixes = comment_directives.RULES.suffixes
    for language in sorted(set(suffixes.values())):
        names = [f"*{suffix}" for suffix, have in suffixes.items() if have == language]
        names += sorted(name for name, have in nameless.items() if have == language)
        globs += f"  {language}: {json.dumps(names)}\n"
    return f"ruleDirs: [{json.dumps(str(RULES / 'rules'))}]\nlanguageGlobs:\n{globs}"


def _marked_hit(found: _Match, markers: Sequence[re.Pattern[str]]) -> Hit | None:
    rule, text = found.get("ruleId", ""), found["text"]
    hit = _hit(found, rule, found.get("message", ""))
    if not (rule.endswith(_COMMENT_RULES) and text.startswith("#")):
        return hit
    starts = [m.start() for p in markers if (m := p.search(text))]
    if not starts:
        return hit
    known = (*comment_directives.RULES.directives, *markers)
    if comment_directives.whole(text, known):
        return None
    kept = comment_directives.bare(text[min(starts) :] if rule.endswith("no-comment") else text, known)
    prose = f"{rule.partition('-')[0]}-directive-prose"
    return replace(hit, rule=prose, message=_PROSE, replacement=kept)


def _rule_applies(found: _Match) -> bool:
    return found.get("ruleId", "") not in _REGISTERING or "tests" not in PurePosixPath(found["file"]).parts


def _silenced(repo: Path, configured: Path, targets: dict[str, str]) -> Iterator[Hit]:
    for language in sorted(set(targets.values())):
        named = sorted(n for n, have in targets.items() if have == language)
        options = ["-c", str(configured), "--kind", "comment", "-l", language, "--json=stream", "--no-ignore", "hidden"]
        for batch in _argument_batches(named):
            for found in _json(repo, [_ast_grep(), "run", *options, *batch]):
                if _SILENCE in found["text"]:
                    yield _hit(found, _SILENCE, "`ast-grep-ignore` would hide a finding: delete it and fix the code")


def _script_block(lines: list[str]) -> range:
    if "# /// script" not in lines:
        return range(0)
    start = lines.index("# /// script")
    closed = 0
    for at in range(start + 1, len(lines)):
        if not (lines[at] == "#" or lines[at].startswith("# ")):
            break
        if lines[at] == "# ///":
            closed = at + 1
    return range(start + 1, closed + 1) if closed else range(0)


def _read_by_the_launcher(repo: Path, found: _Match) -> bool:
    if not found.get("ruleId", "").endswith("no-comment"):
        return False
    data = (repo / found["file"]).read_bytes().removeprefix(codecs.BOM_UTF8)
    if found["text"].startswith("#!"):
        return data.startswith(found["text"].encode(errors="surrogateescape"))
    if found.get("ruleId") != "py-no-comment":
        return False
    lines = data.decode(errors="surrogateescape").splitlines()
    line = found["range"]["start"]["line"]
    return line + 1 in _script_block(lines) and lines[line] == found["text"].rstrip()


def publishes_records(repo: Path) -> bool:
    sources = {rel: (repo / rel).read_bytes() for rel, language in code(repo).items() if language == code_files.PYTHON}
    return schema_types.publishes_records(sources)


def _published(repo: Path, targets: dict[str, str], hits: list[Hit], *, records_published: bool) -> list[Hit]:
    languages = {targets[h.path] for h in hits if h.rule in _DOCSTRING_RULES}
    if not languages:
        return hits
    sources = {rel: (repo / rel).read_bytes() for rel, language in targets.items() if language in languages}
    kept, refused, unread = schema_types.docstrings_of(sources)
    out: list[Hit] = []
    for hit in hits:
        place = (hit.path, hit.line)
        if hit.rule not in _DOCSTRING_RULES:
            out.append(hit)
        elif hit.path in unread:
            out.append(
                replace(
                    hit,
                    rule="py-docstring-not-checked",
                    message="docstring not checked: the running Python cannot parse this file; run blueprint with the repo's Python",
                    replacement=None,
                )
            )
        elif place in refused and records_published:
            out.append(replace(hit, rule=_SCHEMA[0], message=_SCHEMA[1], replacement=None))
        elif place not in kept:
            out.append(hit)
    return out


def scan(repo: Path, targets: dict[str, str], *, records_published: bool) -> list[Hit]:
    hits: list[Hit] = []
    markers = comment_directives.markers(repo)
    with tempfile.TemporaryDirectory(prefix="comment-ban-") as tmp:
        configured = Path(tmp) / "sgconfig.yml"
        configured.write_text(_sgconfig(targets), encoding="utf-8")
        options = ["-c", str(configured), "--json=stream", "--no-ignore", "hidden"]
        for batch in _argument_batches(sorted(targets)):
            found = _json(repo, [_ast_grep(), "scan", *options, *batch])
            judged = (_marked_hit(one, markers) for one in found if _rule_applies(one) and not _read_by_the_launcher(repo, one))
            hits.extend(hit for hit in judged if hit is not None)
        hits.extend(_silenced(repo, configured, targets))
    hits = _published(repo, targets, hits, records_published=records_published)
    return sorted(hits, key=lambda h: (h.path, h.start, h.rule))


def over(repo: Path, hits: list[Hit], today: date) -> list[Hit]:
    granted = approvals.granted(repo, today)
    by: dict[tuple[str, str], list[Hit]] = {}
    for hit in hits:
        by.setdefault((hit.rule, hit.path), []).append(hit)
    return [h for (rule, path), found in by.items() if len(found) > granted.get((APPROVAL_PREFIX + rule, path), 0) for h in found]


def _cut(data: bytes, hit: Hit) -> bytes:
    start, end = hit.start, hit.end
    new = (hit.replacement or "").encode()
    line_start = data.rfind(b"\n", 0, start) + 1
    newline = data.find(b"\n", end)
    line_end = len(data) if newline < 0 else newline + 1
    before, after = data[line_start:start], data[end:line_end]
    if hit.rule.endswith("directive-prose"):
        return data[:start] + new + data[end:]
    if not new:
        if not before.strip() and not after.strip():
            return data[:line_start] + data[line_end:]
        if not after.strip():
            return data[:line_start] + before.rstrip() + after.lstrip(b" \t") + data[line_end:]
        new = b"\n" if b"\n" in data[start:end] else b""
        if not new and before[-1:].isalnum() and after[:1].isalnum():
            new = b" "
    return data[:start] + new + data[end:]


def held(hits: list[Hit]) -> bool:
    return any(h.rule in _REGISTERING for h in hits)


def blocking_first(hits: list[Hit]) -> list[Hit]:
    return sorted(hits, key=lambda h: h.rule not in _REGISTERING)


def fix(repo: Path, targets: dict[str, str], *, records_published: bool) -> list[str]:
    targets = {rel: targets[rel] for rel in code_files.authored(list(targets), repo)}
    touched: set[str] = set()
    for _ in range(3):
        removable: dict[str, list[Hit]] = {}
        hits = scan(repo, targets, records_published=records_published)
        kept = _DOCSTRING_RULES if held(hits) else frozenset[str]()
        for hit in hits:
            if hit.replacement is not None and hit.rule not in kept:
                removable.setdefault(hit.path, []).append(hit)
        if not removable:
            break
        for rel, hits in removable.items():
            path = repo / rel
            data = path.read_bytes()
            limit = len(data) + 1
            for hit in sorted(hits, key=lambda h: h.start, reverse=True):
                if hit.end <= limit:
                    data = _cut(data, hit)
                    limit = hit.start
            path.write_bytes(data)
            touched.add(rel)
    return sorted(touched)


def judge(repo: Path, files: Sequence[str] | None = None) -> int:
    try:
        today = approvals.local_today()
        hits = over(repo, scan(repo, code(repo, files), records_published=True), today)
        found = blocking_first(comment_frozen.unfrozen(repo, hits, today))
    except ValueError as exc:
        sys.stderr.write(f"comments: {exc}\n")
        return 2
    for hit in found[:_SHOWN]:
        sys.stdout.write(f"{hit.path}:{hit.line}: {hit.rule}\n")
    if found:
        more = f"... and {len(found) - _SHOWN} more\n" if len(found) > _SHOWN else ""
        messages = "".join(f"{rule}: {message}\n" for rule, message in sorted({(h.rule, h.message) for h in found}))
        sys.stdout.write(f"{more}{messages}")
    return 1 if found else 0


def command(repo: Path, *, fix_them: bool) -> int:
    if fix_them:
        try:
            for rel in fix(repo, code(repo), records_published=True):
                sys.stdout.write(f"fixed {rel}\n")
            if held(scan(repo, code(repo), records_published=True)):
                sys.stdout.write("no docstring was removed: a call below reads one. Give each such call its text, then run --fix again\n")
        except ValueError as exc:
            sys.stderr.write(f"comments: {exc}\n")
            return 2
    return judge(repo)
