"""Lossless scalar styles for YAML line breaks."""

from __future__ import annotations

from typing import override

from ruamel.yaml.emitter import RoundTripEmitter


class LosslessEmitter(RoundTripEmitter):
    @override
    def choose_scalar_style(self) -> str | None:
        # YAML folds or normalizes literal line breaks; double quotes escape them.
        if any(char in self.event.value for char in "\n\r\x85\u2028\u2029"):
            return '"'
        return super().choose_scalar_style()
