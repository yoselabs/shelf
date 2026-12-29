from __future__ import annotations

import re
from uuid import UUID

from any_clock import Ids, NativeIds, SequenceIds


def test_native_ids_have_the_documented_shapes_and_are_fresh() -> None:
    ids: Ids = NativeIds()
    assert re.fullmatch(r"[0-9a-f]{32}", ids.hex())
    assert UUID(ids.uuid())
    assert re.fullmatch(r"[0-9a-f]{32}", ids.token(16))
    assert ids.hex() != ids.hex()


def test_sequence_ids_are_deterministic_distinct_and_shaped_like_the_real_ones() -> None:
    first, second = SequenceIds(), SequenceIds()
    produced = [first.hex(), first.uuid(), first.token(4), first.hex()]
    assert produced == [second.hex(), second.uuid(), second.token(4), second.hex()]
    assert len(set(produced)) == 4
    assert re.fullmatch(r"[0-9a-f]{32}", produced[0])
    assert UUID(produced[1])
    assert len(produced[2]) == 8
