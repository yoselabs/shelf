from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, replace
from datetime import date
from typing import TYPE_CHECKING

from blueprint import config, hidden_files, owner_yes, rendered_header
from blueprint.exemption import Shape
from blueprint.model_walk import as_list, toml_table
from blueprint.toml_spans import Spans, Token, lex, statements

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

_ARRAY_KINDS: dict[tuple[str, ...], str] = {
    ("override",): "override",
    ("tool", "blueprint", "waivers"): "waiver",
    ("approval",): "approval",
}
_PAIR_WIDTH = 2
_OWNER_KEYS = frozenset({"decided_by", "confirmed_on", "said", "approved_claim"})
_CHANGING_KEYS = _OWNER_KEYS | {"reason", "count", "until", "expires", "since", "adr"}


def _exception_identity_value(value: object) -> str:
    if isinstance(value, date):
        return value.isoformat()
    message = f"unsupported exception identity value: {type(value).__name__}"
    raise TypeError(message)


def literal(value: object) -> str:
    return value.isoformat() if isinstance(value, date) else json.dumps(value, ensure_ascii=False)


def patch_text(text: str, edits: Sequence[tuple[int, int, str]]) -> str:
    after = text
    for start, end, replacement in sorted(set(edits), reverse=True):
        after = after[:start] + replacement + after[end:]
    tomllib.loads(after)
    return after


def comma_prefix(raw: str) -> str:
    tokens = [token for token in lex(raw) if token.kind not in {"\n", "end"}]
    return ", " if len(tokens) > _PAIR_WIDTH and tokens[-2].kind != "," else " "


def _exception_cut(text: str, tokens: Sequence[Token]) -> tuple[int, int]:
    start = text.rfind("\n", 0, tokens[0].start) + 1
    end = tokens[-1].end
    stop = text.find("\n", end)
    stop = len(text) if stop == -1 else stop + 1
    return start, stop if not text[end:stop].strip() else end


@dataclass(frozen=True)
class Record:
    file: str
    kind: str
    path: tuple[str, ...]
    ordinal: int
    data: dict[str, object]
    parts: tuple[tuple[Token, ...], ...]
    occurrence: int = 0
    inline: tuple[int, int] | None = None
    inline_key: int | None = None

    @property
    def approved_claim(self) -> str:
        return str(self.data.get("approved_claim", ""))

    @property
    def id(self) -> str:
        fixed = {k: v for k, v in self.data.items() if k not in _CHANGING_KEYS}
        value = [self.file, self.kind, self.path, self.occurrence, fixed]
        return rendered_header.body_digest(json.dumps(value, sort_keys=True, default=_exception_identity_value))[:12]

    @property
    def where(self) -> str:
        return ".".join(self.path)

    @property
    def subject(self) -> str:
        names = ("id", "rule", "scope", "file", "project")
        return " ".join(str(self.data[k]) for k in names if self.data.get(k)) if self.kind != "allow" else self.path[1]

    def remove(self, text: str) -> list[tuple[int, int, str]]:
        if self.inline is not None:
            start, end = self.inline
            if self.inline_key is not None:
                start = self.inline_key
            tokens = [t for t in lex(text) if t.kind not in {"\n", "end"}]
            previous = next((t for t in reversed(tokens) if t.end <= start), None)
            following = next((t for t in tokens if t.start >= end), None)
            cuts = [(start, end, "")]
            comma = following if following and following.kind == "," else previous
            if comma and comma.kind == ",":
                cuts.append((comma.start, comma.end, ""))
            return cuts
        return [(*_exception_cut(text, part), "") for part in self.parts]

    def stamp(self, text: str, fields: Mapping[str, object]) -> list[tuple[int, int, str]]:
        start, fragment, record_path = self._record_fragment(text)
        spans = Spans(fragment)
        edits: list[tuple[int, int, str]] = []
        missing = dict(fields)
        for key, value in fields.items():
            if places := spans.ranges.get((*record_path, key)):
                left, right = places[0]
                edits.append((start + left, start + right, literal(value)))
                missing.pop(key)
        if not missing:
            return edits
        if places := spans.ranges.get(record_path):
            left, right = places[0]
            raw = fragment[left:right]
            addition = ", ".join(f"{k} = {literal(v)}" for k, v in missing.items())
            if raw.startswith("{"):
                insert = start + right - 1
                edits.append((insert, insert, comma_prefix(raw) + addition))
            else:
                edits.append((start + left, start + right, "{ reason = " + raw + ", " + addition + " }"))
            return edits
        edits.append(self._record_append_fields(text, missing))
        return edits

    def _record_fragment(self, text: str) -> tuple[int, str, tuple[str, ...]]:
        if self.inline is not None:
            start, end = self.inline
            prefix = "record = "
            fragment = prefix + text[start:end]
            start -= len(prefix)
            record_path = ("record",)
        else:
            start = self.parts[0][0].start
            end = self.parts[-1][-1].end
            fragment = text[start:end]
            record_path = self.path
            if self.kind == "allow" and self.parts[0][0].kind != "[" and self.parts[0][0].key() != "allow":
                prefix_table = "[allow]\n"
                fragment = prefix_table + fragment
                start -= len(prefix_table)
        return start, fragment, record_path

    def _record_append_fields(self, text: str, missing: Mapping[str, object]) -> tuple[int, int, str]:
        newline = "\r\n" if "\r\n" in text else "\n"
        prefix = ""
        if self.kind == "allow" and self.parts[0][0].kind != "[":
            equal = next(i for i, token in enumerate(self.parts[0]) if token.kind == "=")
            header_path = tuple(token.key() for token in self.parts[0][:equal] if token.kind != ".")
            prefix = ".".join(literal(k) for k in header_path[:-1]) + "."
        stop = text.find("\n", self.parts[-1][-1].end)
        insert = len(text) if stop == -1 else stop + 1
        separator = newline if stop == -1 else ""
        extra = separator + "".join(f"{prefix}{k} = {literal(v)}{newline}" for k, v in missing.items())
        return insert, insert, extra


def _record_tables(text: str, file: str, document: Mapping[str, object]) -> list[Record]:
    grouped: dict[tuple[tuple[str, ...], int], list[tuple[Token, ...]]] = {}
    table: tuple[str, ...] = ()
    active: tuple[tuple[str, ...], int] | None = None
    counters: dict[tuple[str, ...], int] = {}
    for part in statements(lex(text)):
        if part[0].kind == "[":
            array = part[1].kind == "["
            width = _PAIR_WIDTH if array else 1
            table = tuple(t.key() for t in part[width:-width] if t.kind != ".")
            if array and table in _ARRAY_KINDS:
                ordinal = counters.get(table, 0)
                counters[table] = ordinal + 1
                active = table, ordinal
            elif not array and len(table) == _PAIR_WIDTH and table[0] == "allow":
                active = table, 0
            else:
                active = None
            if active is not None:
                grouped.setdefault(active, []).append(tuple(part))
            continue
        equal = next(i for i, token in enumerate(part) if token.kind == "=")
        path = table + tuple(t.key() for t in part[:equal] if t.kind != ".")
        key = (path[:_PAIR_WIDTH], 0) if len(path) >= _PAIR_WIDTH and path[0] == "allow" else active
        if key is not None:
            grouped.setdefault(key, []).append(tuple(part))
    out = []
    for (path, ordinal), parts in grouped.items():
        kind = "allow" if path[0] == "allow" else _ARRAY_KINDS[path]
        parent = toml_table(document, *path[:-1])
        raw = parent.get(path[-1])
        value = as_list(raw)[ordinal] if kind != "allow" else raw
        data = dict(toml_table(value)) if isinstance(value, dict) else {"reason": value}
        out.append(Record(file, kind, path, ordinal, data, tuple(parts)))
    return out


def documents(repo: Path) -> dict[str, str]:
    names = (*config.state_files(repo), hidden_files.ALLOW_FILE, config.manifest(repo).relative_to(repo).as_posix())
    out = {}
    for name in dict.fromkeys(names):
        path = repo / name
        if path.is_symlink() or (path.exists() and not path.resolve().is_relative_to(repo.resolve())):
            message = f"exception file must be a regular file inside the repo: {name}"
            raise ValueError(message)
        if path.is_file():
            out[name] = path.read_bytes().decode("utf-8")
            tomllib.loads(out[name])
    return out


def accepted_overrides(repo: Path, today: date) -> frozenset[tuple[str, str]]:
    docs = documents(repo)
    return frozenset(
        (str(record.data.get("id", "")), str(record.data.get("project", "")))
        for record in records(docs)
        if record.kind == "override"
        and not record.data.get("scope")
        and Shape.OVERRIDE.parse(record.data).lacks_yes(today) is None
        and Shape.OVERRIDE.parse(record.data).lapsed(today) is None
        and isinstance(said := record.data.get("said"), str)
        and said.strip()
        and record.approved_claim == owner_yes.confirmation_token(docs.values(), record.data, record.where)
    )


def records(docs: Mapping[str, str]) -> list[Record]:
    out = []
    for name, text in docs.items():
        if not name.endswith(".toml"):
            continue
        document = tomllib.loads(text)
        found = _record_tables(text, name, document)
        out.extend(found)
        spans = Spans(text)
        seen = {(r.path, r.ordinal) for r in found}
        candidates = [
            (path, kind, index, toml_table(raw))
            for path, kind in _ARRAY_KINDS.items()
            for index, raw in enumerate(as_list(toml_table(document, *path[:-1]).get(path[-1])))
        ]
        candidates += [
            (("allow", key), "allow", 0, toml_table(raw) if isinstance(raw, dict) else {"reason": raw})
            for key, raw in toml_table(document, "allow").items()
        ]
        for path, kind, ordinal, data in candidates:
            if (path, ordinal) in seen:
                continue
            value_path = path if kind == "allow" else (*path, ordinal)
            if not (places := spans.ranges.get(value_path)):
                message = f"cannot locate exception {path!r} in {name} without changing other bytes"
                raise ValueError(message)
            inline_key = spans.keys[path][-1].start if kind == "allow" else None
            out.append(Record(name, kind, path, ordinal, data, (), inline=places[0], inline_key=inline_key))
    occurrences: dict[str, int] = {}
    numbered = []
    for record in out:
        identity = record.id
        occurrence = occurrences.get(identity, 0)
        occurrences[identity] = occurrence + 1
        numbered.append(replace(record, occurrence=occurrence))
    return numbered


def destination(repo: Path, docs: Mapping[str, str], kind: str) -> tuple[str, tuple[str, ...]]:
    existing = [r for r in records(docs) if r.kind == kind]
    if existing:
        record = existing[0]
        return record.file, record.path if kind != "allow" else ("allow",)
    if kind == "allow":
        return hidden_files.ALLOW_FILE, ("allow",)
    return next(iter(config.state_files(repo)), config.STATE_FILE), {
        "override": ("override",),
        "waiver": ("tool", "blueprint", "waivers"),
        "approval": ("approval",),
    }[kind]


def append_record(text: str, path: tuple[str, ...], data: Mapping[str, object]) -> str:
    spans = Spans(text)
    parent_path = ("allow",) if path[0] == "allow" else path
    if places := spans.ranges.get(parent_path):
        left, right = places[0]
        raw = text[left:right]
        added = "{ " + ", ".join(f"{k} = {literal(v)}" for k, v in data.items()) + " }"
        if path[0] == "allow":
            added = literal(path[1]) + " = " + added
        prefix = comma_prefix(raw)
        return patch_text(text, [(right - 1, right - 1, prefix + added)])
    newline = "\r\n" if "\r\n" in text else "\n"
    separator = "" if not text or text.endswith("\n") else newline
    header = "[[" + ".".join(literal(k) for k in path) + "]]"
    if path[0] == "allow":
        header = "[" + ".".join(literal(k) for k in path) + "]"
    after = text + separator + header + newline + "".join(f"{key} = {literal(value)}{newline}" for key, value in data.items())
    tomllib.loads(after)
    return after


def save(repo: Path, before: Mapping[str, str], after: Mapping[str, str]) -> None:
    for name in after:
        path = repo / name
        actual = path.read_bytes().decode("utf-8") if path.exists() else ""
        if actual != before.get(name, ""):
            message = f"exception file changed while planning: {name}"
            raise ValueError(message)
        if path.is_symlink() or not path.resolve().is_relative_to(repo.resolve()):
            message = f"exception file must stay inside the repo: {name}"
            raise ValueError(message)
    for name, text in after.items():
        if text != before.get(name, ""):
            path = repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
