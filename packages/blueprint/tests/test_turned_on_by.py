from __future__ import annotations

from blueprint import checkpoints


def test_every_listed_row_says_what_turns_it_on() -> None:
    first_words = {row.id: row.turned_on_by.split(" ")[0] for row in checkpoints.listing()}
    assert [check for check, word in first_words.items() if "_" in word] == []
