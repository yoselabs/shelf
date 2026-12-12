"""Consume shell control grammar without reporting patterns as programs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from any_shell_policy.lex import Raw

_PREFIXES = frozenset({"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "in"})
_CLOSERS = frozenset({"done", "fi"})


@dataclass
class Grammar:
    cases: list[bool] = field(default_factory=list)

    def words(self, raw: Raw) -> list[str]:
        words = self._words(raw)
        if raw.ending == ";;" and self.cases:
            self.cases[-1] = True
        return words

    def _pattern(self, raw: Raw) -> bool:
        if not self.cases or not self.cases[-1]:
            return False
        if not raw.quoted_head and raw.words and raw.words[0] in {"case", "esac"}:
            return False
        if raw.ending == ")":
            self.cases[-1] = False
        return True

    def _words(self, raw: Raw) -> list[str]:
        words = list(raw.words)
        if self._pattern(raw):
            return []
        if raw.quoted_head:
            return words
        while words:
            head = words[0]
            if head == "esac":
                if self.cases:
                    self.cases.pop()
                words.pop(0)
            elif head == "case":
                self.cases.append(raw.ending != ")")
                return []
            elif head in _PREFIXES or (head in _CLOSERS and len(words) == 1):
                words.pop(0)
            elif head == "function":
                words = words[2:]
            elif head in {"for", "select"} or raw.ending == "(" or (any(c in head for c in "*?[") and head != "["):
                return []
            else:
                break
        return words
