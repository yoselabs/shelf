from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True, frozen=True)
class Record:
    text: str
    links: tuple[tuple[str, str], ...]
    heading_text: str | None
    heading_link: tuple[str, str] | None
    depth: int
    markdown: str


@dataclass(slots=True, frozen=True)
class RecordSet:
    records: tuple[Record, ...]
    container: str
    child_signature: str
    max_depth: int

    @property
    def is_threaded(self) -> bool:
        return self.max_depth > 0

    def to_markdown(self) -> str:
        label = "Discussion" if self.is_threaded else "Listing"
        noun = "comments" if self.is_threaded else "records"
        body = "\n".join(r.markdown for r in self.records)
        return f"### {label} ({len(self.records)} {noun})\n\n{body}"
