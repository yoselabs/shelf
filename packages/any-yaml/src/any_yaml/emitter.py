"""Lossless scalar styles for YAML line breaks."""

from __future__ import annotations

from typing import override

from ruamel.yaml.emitter import RoundTripEmitter, ScalarAnalysis


def _needs_escape(text: str) -> bool:
    # LF already has lossless styles; changing those loses folds and header comments.
    return any(char in text for char in "\r\x85\u2028\u2029")


class LosslessEmitter(RoundTripEmitter):
    @override
    def choose_scalar_style(self) -> str | None:
        if _needs_escape(self.event.value):
            return '"'
        return super().choose_scalar_style()

    @override
    def analyze_scalar(self, scalar: str) -> ScalarAnalysis:
        analysis = super().analyze_scalar(scalar)
        if _needs_escape(scalar):
            # Escaped breaks fit on one physical line, including in a simple key.
            analysis.multiline = False
        return analysis

    @override
    def process_scalar(self) -> None:
        # ruamel's width wrapping can insert a space immediately after an escape.
        width = self.best_width
        try:
            if _needs_escape(self.event.value):
                self.best_width = float("inf")
            super().process_scalar()
        finally:
            self.best_width = width
