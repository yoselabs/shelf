from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from sqlite_sidecar import connect

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

DEFAULT_TOKENIZE = "porter unicode61 remove_diacritics 2"

_WORD_CHAR = r"[^\W_]"

_PHRASE_RE = re.compile(r'"([^"]*)"')
_ID_INNER = frozenset("/-_.:")
_EDGE_PUNCT = "\"'`.,;:!?()[]{}<>"


class FtsQueryError(ValueError):
    pass


class Fold:
    def __init__(self, table: Mapping[str, str] | None = None) -> None:
        table = dict(table or {})
        for src, dst in table.items():
            if len(src) != 1 or len(dst) != 1 or "'" in (src, dst):
                msg = f"a fold maps one letter to one letter, not a quote: {src!r} -> {dst!r}"
                raise FtsQueryError(msg)
        self._table = table
        self._translate = str.maketrans(table)
        groups: dict[str, set[str]] = {}
        for src, dst in table.items():
            groups.setdefault(dst.lower(), {dst.lower()}).add(src.lower())
        self._classes: dict[str, str] = {}
        for members in groups.values():
            cls = "[" + "".join(re.escape(ch) for ch in sorted(members)) + "]"
            for ch in members:
                self._classes[ch] = cls
                self._classes[ch.upper()] = cls

    @property
    def table(self) -> dict[str, str]:
        return dict(self._table)

    def text(self, text: str) -> str:
        return text.translate(self._translate)

    def sql(self, expr: str) -> str:
        for src, dst in self._table.items():
            expr = f"replace({expr}, '{src}', '{dst}')"
        return expr

    def literal(self, text: str) -> str:
        return "".join(self._classes.get(ch) or re.escape(ch) for ch in text)


NO_FOLD = Fold()


@dataclass(frozen=True)
class ParsedQuery:
    words: tuple[str, ...]
    exact: tuple[str, ...]

    @property
    def is_empty(self) -> bool:
        return not self.words and not self.exact

    @property
    def is_identifier(self) -> bool:
        return not self.words and bool(self.exact)


def is_identifier_token(token: str) -> bool:
    if any(ch.isdigit() for ch in token):
        return True
    return any(ch in _ID_INNER for ch in token[1:-1])


def parse(query: str) -> ParsedQuery:
    exact: list[str] = []
    words: list[str] = []
    rest = query
    if query.count('"') >= 2:
        exact.extend(p.strip() for p in _PHRASE_RE.findall(query) if p.strip())
        rest = _PHRASE_RE.sub(" ", query)
    for raw in rest.split():
        token = raw.strip(_EDGE_PUNCT)
        if not any(ch.isalnum() for ch in token):
            continue
        (exact if is_identifier_token(token) else words).append(token)
    return ParsedQuery(words=tuple(words), exact=tuple(exact))


def boundary_pattern(term: str, fold: Fold = NO_FOLD) -> str:
    body = r"\s+".join(fold.literal(part) for part in term.split())
    return rf"(?i)(?<!{_WORD_CHAR}){body}(?!{_WORD_CHAR})"


def word_start(prefix: str, fold: Fold = NO_FOLD) -> str:
    return rf"(?i)(?<!{_WORD_CHAR}){fold.literal(prefix)}"


class Tokens:
    def __init__(self, tokenize: str) -> None:
        self._conn = connect(":memory:")
        self._conn.execute(f"CREATE VIRTUAL TABLE tok USING fts5(body, tokenize='{tokenize}')")
        self._conn.execute("CREATE VIRTUAL TABLE tok_vocab USING fts5vocab(tok, instance)")
        self._lock = threading.Lock()

    def cut(self, texts: Sequence[str]) -> list[list[str]]:
        out: list[list[str]] = [[] for _ in texts]
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.executemany("INSERT INTO tok(rowid, body) VALUES (?, ?)", list(enumerate(texts)))
                rows = self._conn.execute("SELECT doc, term FROM tok_vocab ORDER BY doc, offset").fetchall()
            finally:
                self._conn.execute("ROLLBACK")
        for doc, term in rows:
            out[doc].append(term)
        return out

    def close(self) -> None:
        self._conn.close()


def unstemmed(tokenize: str) -> str:
    return tokenize.removeprefix("porter ")


@cache
def _unstemmed(tokenize: str) -> Tokens:
    return Tokens(unstemmed(tokenize))


def fts_terms(text: str, stopwords: Collection[str], *, fold: Fold = NO_FOLD, tokenize: str = DEFAULT_TOKENIZE) -> list[str]:
    return [t for t in _unstemmed(tokenize).cut([fold.text(text)])[0] if t not in stopwords]


__all__ = [
    "DEFAULT_TOKENIZE",
    "NO_FOLD",
    "Fold",
    "FtsQueryError",
    "ParsedQuery",
    "Tokens",
    "boundary_pattern",
    "fts_terms",
    "is_identifier_token",
    "parse",
    "unstemmed",
    "word_start",
]
