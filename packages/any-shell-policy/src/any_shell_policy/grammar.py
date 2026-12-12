"""Consume shell control grammar without reporting patterns as programs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from any_shell_policy.lex import Raw

_PREFIXES = frozenset({"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "in"})
_CLOSERS = frozenset({"done", "fi"})


def _timing_options_end(words: list[str], i: int) -> int:
    for option in ("-p", "--"):
        if words[i : i + 1] == [option]:
            i += 1
    return i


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
        if 0 not in raw.quoted_words and raw.words and raw.words[0] in {"case", "esac"}:
            return False
        if raw.ending == ")":
            self.cases[-1] = False
        return True

    def _words(self, raw: Raw) -> list[str]:
        words = list(raw.words)
        if self._pattern(raw):
            return []
        i = 0
        while i < len(words):
            head = words[i]
            if i in raw.quoted_words:
                break
            if head == "esac":
                if self.cases:
                    self.cases.pop()
                i += 1
            elif head == "case":
                self.cases.append(raw.ending != ")")
                return []
            elif head in _PREFIXES or (head in _CLOSERS and i + 1 == len(words)):
                i += 1
            elif head == "time" and (i + 1 == len(words) or not words[i + 1].startswith("-") or words[i + 1] in {"-p", "--"}):
                end = _timing_options_end(words, i + 1)
                if words[i + 1 : i + 2] != ["--"] and end < len(words) and words[end].startswith("-"):
                    break
                i = end
            elif head == "function":
                i += 2
            elif head in {"for", "select"} or raw.ending == "(" or (any(c in head for c in "*?[") and head != "["):
                return []
            else:
                break
        return words[i:]
