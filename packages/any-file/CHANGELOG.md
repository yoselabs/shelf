# any-file — changelog

AI-facing only: one line per contract-shape change, arrow notation.

- 0.3.0: new `path_key(path) -> str` (absolute, symlinks resolved; the one map/store key spelling of a path)
- 0.4.0: new `read_head(path, cap) -> Head(text, more)`, `read_tail(path, cap, *, lines=None) -> Tail(text, cut)` (both raise OSError when unreadable), `repo_path`/`unsafe_path(path, *, root, excluded, max_bytes) -> RepoPathCause|None`, `dot_git(name)`, `UnsafeRepoPathError(.why)`, `empty_dir(path, *, within) -> tuple[Path, ...]` (entries that stayed), `ensure_private_dir(path)` (raises OSError); error classes now live in `any_file._errors` (still exported from `any_file`)
