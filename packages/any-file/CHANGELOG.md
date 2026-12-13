# any-file — changelog

AI-facing only: one line per contract-shape change, arrow notation.

- 0.4.2: `unsafe_path` / `repo_path` length limit: `max_bytes` UTF-8 bytes for the whole path → per segment (default 255, NAME_MAX), with no whole-path cap; `RepoPathCause.TOO_LONG.value`: `too long` → `path segment over the UTF-8 byte limit`.

- 0.4.1: inspection (`unsafe_path` / `repo_path`, `dot_git`) reserved `.git` prefix → `.git` segments and filesystem aliases only; accepts `.github`, `.gitignore`, `.gitmodules` and other names merely starting with `.git`; newly refuses `git~1` aliases and Windows absolute paths; refusal causes distinguish NTFS aliases, Windows/POSIX absolute paths, `..` and `.git` segments; git-porcelain's checkout guards are unchanged.
- 0.3.0: new `path_key(path) -> str` (absolute, symlinks resolved; the one map/store key spelling of a path)
- 0.4.0: new `read_head(path, cap) -> Head(text, more)`, `read_tail(path, cap, *, lines=None) -> Tail(text, cut)` (both raise OSError when unreadable), `repo_path`/`unsafe_path(path, *, root, excluded, max_bytes) -> RepoPathCause|None`, `dot_git(name)`, `UnsafeRepoPathError(.why)`, `empty_dir(path, *, within) -> tuple[Path, ...]` (entries that stayed), `ensure_private_dir(path)` (raises OSError); error classes now live in `any_file._errors` (still exported from `any_file`)
