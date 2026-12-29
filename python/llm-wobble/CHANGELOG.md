# llm-wobble changelog

AI-facing only: one line per contract-shape change (old ⇒ new).

- Unreleased: typing declarations ⇒ Python 3.12 annotations; generic subscriptions, call arguments and results unchanged.

- 0.7.0: breaking  ⇒  `Wobbled` is a generic frozen dataclass `Wobbled[T]` (was a `NewType`); `parse_with_policy` returns `Wobbled[T]`, `parse_list_with_policy` `Wobbled[list[T]]`, `unwrap(w: Wobbled[T]) -> T` (was `Any`); policy `default`/`derive` and the `into`/`item` callables take `dict[str, object]` (was `dict[str, Any]`)
- 0.6.0: breaking  ⇒  `strip_fenced_blocks(text, *, json_only=True)` removed: `strip_fenced_json(text)` (blocks opening `[` or `{`; the old default) and `strip_all_fenced_blocks(text)` (every block; the old `json_only=False`); `parse_list_with_policy(..., strip_fences=True)` loses `strip_fences` (fence stripping always runs; a no-op on fence-free text)
