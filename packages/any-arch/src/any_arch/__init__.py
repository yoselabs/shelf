"""The scaffold of a repo-wide architecture test: write the finder and the reasoned rows, get the rest."""

from any_arch.debt import debt, debt_text
from any_arch.rule import Hit, Row, Rule, check, plant, rows
from any_arch.source import Corpus, Source

__all__ = ["Corpus", "Hit", "Row", "Rule", "Source", "check", "debt", "debt_text", "plant", "rows"]
