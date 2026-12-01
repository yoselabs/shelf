"""The anti-pattern catalog is data: every entry has evidence from the a2kay slice map and a threshold the detectors use."""

from __future__ import annotations

from coupling_report import ANTIPATTERNS, THRESHOLDS


def test_every_entry_has_the_five_fields_and_evidence() -> None:
    assert ANTIPATTERNS
    for entry in ANTIPATTERNS:
        assert set(entry) == {"id", "detector", "threshold", "remedy", "seen_in"}
        assert entry["seen_in"], entry["id"]
        assert all(isinstance(line, str) and "a2kay-slice-map" in line for line in entry["seen_in"])


def test_ids_are_unique_and_thresholds_are_the_ones_the_detectors_read() -> None:
    ids = [e["id"] for e in ANTIPATTERNS]
    assert len(ids) == len(set(ids))
    for entry in ANTIPATTERNS:
        for key, value in entry["threshold"].items():
            assert THRESHOLDS[key] == value
