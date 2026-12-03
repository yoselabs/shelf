# any-frontmatter — changelog

AI-facing only: one line per contract-shape change, arrow notation.

- unreleased: breaking (types only)  ⇒  `Document.frontmatter` `dict[str, Any]` ⇒ `dict[str, object]`
- 0.3.0: `Document.__str__` is the file text (`dump(doc)`); a consumer can build a `Document`, add header keys and `write` it
- 0.2.0: runtime dependency on content-digest (`version_of` is `digest_text(..., length=64)`, same sha256 hex as before); runtime dependency on atomic-io; `write(path, doc)` unchanged on disk (UTF-8, no newline translation, fsync, same-directory swap, parents created); old file survives a failed write
