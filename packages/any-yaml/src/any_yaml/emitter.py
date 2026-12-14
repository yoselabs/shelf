"""Lossless scalar styles for YAML line breaks."""

from __future__ import annotations

import io
from typing import override

from ruamel.yaml.emitter import RoundTripEmitter, ScalarAnalysis
from ruamel.yaml.error import CommentMark
from ruamel.yaml.events import ScalarEvent
from ruamel.yaml.tokens import CommentToken

SIMPLE_KEY_LIMIT = 1024


def needs_escape(text: str) -> bool:
    # LF already has lossless styles; changing those loses folds and header comments.
    return any(char in text for char in "\r\x85\u2028\u2029") and not has_surrogate(text)


def has_surrogate(text: str) -> bool:
    return any("\ud800" <= char <= "\udfff" for char in text)


def quoted_key(text: str) -> str:
    out = io.StringIO()
    RoundTripEmitter(out, allow_unicode=True).write_double_quoted(text, split=False)
    return out.getvalue()


class LosslessEmitter(RoundTripEmitter):
    @override
    def choose_scalar_style(self) -> str | None:
        if needs_escape(self.event.value):
            return '"'
        return super().choose_scalar_style()

    @override
    def analyze_scalar(self, scalar: str) -> ScalarAnalysis:
        analysis = super().analyze_scalar(scalar)
        if needs_escape(scalar):
            # Escaped breaks fit on one physical line, including in a simple key.
            analysis.multiline = False
        return analysis

    @override
    def process_scalar(self) -> None:
        # ruamel's width wrapping can insert a space immediately after an escape.
        width = self.best_width
        try:
            if self.event.style == '"':
                self._preserve_header_comment()
            if needs_escape(self.event.value):
                self.best_width = float("inf")
            super().process_scalar()
        finally:
            self.best_width = width

    def _preserve_header_comment(self) -> None:
        header = self.event.comment[1] if self.event.comment else None
        if header and all(isinstance(part, str) for part in header):
            tail = self.event.comment[0]
            text = "".join(header).lstrip() + "\n" + (tail.value if tail else "")
            self.event.comment = [CommentToken(text, CommentMark(0)), None]


class FlowEmitter(LosslessEmitter):
    @override
    def check_simple_key(self) -> bool:
        if not isinstance(self.event, ScalarEvent) or not needs_escape(self.event.value):
            return super().check_simple_key()
        length = len(quoted_key(self.event.value))
        if self.event.anchor is not None:
            length += len(self.prepare_anchor(self.event.anchor)) + 2
        if not self.event.implicit[1] or self.canonical:
            length += len(self.prepare_tag(self.event.ctag)) + 1
        # A targeted scalar is nonempty and double-quoted without physical line breaks.
        return length <= SIMPLE_KEY_LIMIT
