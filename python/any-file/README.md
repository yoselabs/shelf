# any-file

**Stop caring what a file's name and bytes say.** The checks a program needs before it
writes a file someone else named, and the media type it should record, the same on every
host.

```python
import any_file as af

af.safe_name("Résumé.pdf")             # bare basename, NFC: one spelling per name
af.safe_name("../evil")                # UnsafeNameError
af.resolve_within(root, "sub/x.pdf")   # resolved path, inside root
af.resolve_within(root, "../../etc")   # PathEscapeError
af.looks_binary(data)                  # a NUL in the first 8 KiB
af.name_collision(["Report.pdf"], "report.pdf")  # 'Report.pdf': one file on macOS, two in git
af.media_type("budget.xlsx")           # 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
af.media_type("x.bin", declared="image/png")     # the caller's word wins
af.media_type("noext")                 # 'application/octet-stream'
af.is_text_media("application/json")   # True: text/*, JSON, NDJSON
af.slugify("Проект: план v1.2")         # 'proekt-plan-v1-2'
af.secret_pattern("deploy/.env.prod")   # '.env.*' — None for 'token.png'
af.read_tail(log, 4096)                # Tail(text, cut): last bytes from a line boundary; OSError if unreadable
af.read_head(log, 4096)                # Head(text, more): first bytes, a cut character dropped
af.repo_path("docs/x.md", root="docs/")  # 'docs/x.md'; UnsafeRepoPathError (.why) on '.GIT/x', '../x', 'a\\b' ...
af.empty_dir(scratch, within=slot)     # () when all gone, else the entries that stayed; links unlinked, never followed
af.ensure_private_dir(scratch)         # exists with mode 0700, or OSError
```

## Rules

- `safe_name` refuses an empty name, `.`, `..` and any name holding a separator (`/`, `\`,
  `os.sep`, `os.altsep`), rather than quietly taking a basename: a caller who meant to
  write elsewhere is refused loudly. It returns the NFC form (macOS hands back decomposed
  accents; git and Linux compare bytes).
- `resolve_within(root, ref)` resolves `ref` (relative or absolute, symlinks followed)
  and refuses anything that lands outside the resolved `root`.
- `name_collision(existing, name)` names the existing entry equal to `name` only after
  case folding and NFC; an exact match is not a collision.
- `media_type(name, declared=None)` reads **a table this package owns**, never the
  host's `/etc/mime.types`: a slim container image has none, and `.xlsx` or `.docx` came
  back unknown there. The table is Python's built-in one plus the office (OOXML, ODF),
  JSON-lines, YAML, TOML and common audio, image and video types, and every allow-worthy extension a common `mime.types` names (`.mpga`, `.wmv`, `.psd`, …) plus `.amr`. A compression suffix is
  an encoding: `genome.vcf.gz` is `text/x-vcard`.
- `slugify(text, max_length=48, fallback="untitled")` transliterates first (anyascii, ISC;
  `python-slugify`'s transliterator is Artistic/GPL-dual), then keeps `[a-z0-9]` runs joined
  by `-`. Without transliteration a Cyrillic or CJK title collapses to nothing, and every
  such name shares the fallback. anyascii is the identity on ASCII, so ASCII slugs are what
  the regex alone gives. The cap bounds the result, and a cut leaves no trailing hyphen.
- `secret_pattern(path)` matches the basename, case-insensitively, against
  `SECRET_NAME_PATTERNS`: files that hold a credential because of what they are (`.env*`,
  `*.pem`, `*.key`, `credentials.json`, `.netrc`, SSH private keys, …), never a name that
  merely mentions a secret (`token.png`). What to do about a match is the caller's policy.
- `read_head` / `read_tail` read a bounded part of a regular file as UTF-8 (`replace`) and
  raise `OSError` for anything unreadable (missing, a directory, a FIFO); they never create. A
  tail starts at a line boundary (a cut first line is dropped, so one line longer than the cap
  comes back empty and `cut`); `lines=` keeps the last N. A head drops a character the cap cut.
- `unsafe_path` / `repo_path` judge a path an agent or user proposed as a repo file: at most
  255 UTF-8 bytes per segment (`max_bytes`), no whole-path cap, no NUL, newline or backslash, under `root`, under no `excluded` prefix
  (case-folded), something below the root, no absolute path or empty, `.` or `..` part, and no
  Git metadata directory part: `.git` after dropping format characters, case folding and
  trimming trailing dots/spaces, or NTFS's `git~1` alias (including alternate data streams).
  `.github`, `.gitignore` and `.gitattributes` are ordinary inspection paths. HFS+ reads
  `.G\u200bIT` as `.git`. `unsafe_path` returns the first `RepoPathCause`; `repo_path` raises
  `UnsafeRepoPathError` naming the path and the cause.
- `empty_dir(path, *, within)` removes every entry and keeps the directory. `path` must resolve
  inside `within` and be a real directory (not a link); a link inside is unlinked, never
  followed; a directory an agent made unreadable, or one its parent forbids removing, gets
  owner `rwx` and one retry; the entries that stayed are returned. `ensure_private_dir` makes 0700
  through a descriptor opened without following a link (a link or file there raises).
- Errors: `UnsafeNameError` and `PathEscapeError`, both `AnyFileError`, carrying `value`.

Stdlib, plus anyascii for `slugify`.
