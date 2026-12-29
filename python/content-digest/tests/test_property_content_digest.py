from __future__ import annotations

import io

from content_digest import digest_bytes, digest_stream
from hypothesis import given, settings
from hypothesis import strategies as st


@given(data=st.binary(max_size=5000), length=st.integers(min_value=1, max_value=64))
@settings(max_examples=100, deadline=None)
def test_property_digest_stream_equals_digest_bytes(data: bytes, length: int) -> None:
    stream = io.BytesIO(data)
    assert digest_stream(stream, length=length) == digest_bytes(data, length=length)
    assert stream.tell() == len(data)
