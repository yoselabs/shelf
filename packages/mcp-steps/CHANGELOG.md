# mcp-steps — changelog

AI-facing only: one line per contract-shape change (old ⇒ new).

- unreleased: breaking (types only)  ⇒  `call()` `Any` ⇒ `JsonObject | None` (`dict[str, object]`); `result_of()`, `refusal_of()` `dict[str, Any]` ⇒ `dict[str, object]`; `session()` `Client[Any]` ⇒ `ClientSlice`
