"""RealGit's reads: every parser lives in ``real_parse``, every argv here. A read never changes the repository
(``--no-optional-locks`` where git would otherwise refresh the index)."""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Final

from git_porcelain import ignore_rules, real_cache, real_env, real_parse
from git_porcelain.api import Diff, Dirty, Health, LogEntry, Relation, RepoIdentity, Sha, Snapshot, Tree, TreeId, WorktreeInfo
from git_porcelain.errors import GitUnavailable, MissingRemote, MissingRevision, NotRegularFile
from git_porcelain.real_done import unavailable
from git_porcelain.repo_paths import unsafe_repo_path
from git_porcelain.revision_validation import validate_revisions

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from git_porcelain.real import RealRepo, RealWorktree

__all__ = [
    "branches",
    "commit",
    "diff",
    "dirty",
    "git_dir_of",
    "grep_tracked",
    "head_of",
    "health",
    "history",
    "identity",
    "landed",
    "read_objects",
    "read_regular",
    "read_regular_many",
    "relate",
    "snapshot",
    "tree",
    "unmerged",
    "worktrees",
]

_NO_LOCK: Final = "--no-optional-locks"
_CONFIG_KEYS: Final = r"^(core\.(worktree|bare)|extensions\.worktreeconfig)$"


def _rev_memo[T](repo: RealRepo, key: object, revs: Sequence[str], compute: Callable[[], T]) -> T:
    """Memoize an answer about revisions: forever when all are shas, while the ref files are unchanged otherwise."""
    if all(real_cache.is_sha(r) for r in revs):
        return repo.memo(key, compute)
    return real_cache.refs_memo(repo, key, revs, compute)


def head_of(wt: RealWorktree) -> Sha | None:
    """HEAD's commit; None on an unborn branch."""
    done = wt.try_run("rev-parse", "--verify", "-q", "HEAD")
    return Sha(done.out.strip()) if done.rc == 0 and done.out.strip() else None


def git_dir_of(wt: RealWorktree) -> Path:
    found = wt.repo.git_dir(wt.path)
    return found if found is not None else Path(wt.run("rev-parse", "--absolute-git-dir").out.strip())


def unmerged(wt: RealWorktree) -> tuple[str, ...]:
    out = wt.try_run("diff", "--name-only", "--diff-filter=U", "-z").out
    return tuple(sorted(p for p in out.split("\0") if p))


# -- Repo -------------------------------------------------------------------------------------------------
def identity(repo: RealRepo) -> RepoIdentity:
    def compute() -> RepoIdentity:
        common = Path(repo.run(repo.path, "rev-parse", "--path-format=absolute", "--git-common-dir").out.strip())
        try:
            url = repo.remote_url("origin")
        except MissingRemote:
            url = None
        root = common.parent if common.name == ".git" else common
        return RepoIdentity(root, common, url, hashlib.sha1(str(common).encode(), usedforsecurity=False).hexdigest()[:12])

    return repo.memo(("identity",), compute)


def relate(repo: RealRepo, a: str, b: str) -> Relation:
    validate_revisions(a, b)

    def compute() -> Relation:
        base = repo.try_run(repo.path, "merge-base", "--end-of-options", a, b)
        if base.rc not in (0, 1):
            raise unavailable(("merge-base", a, b), base)
        counts = repo.run(repo.path, "rev-list", "--left-right", "--count", "--end-of-options", f"{a}...{b}").out.split()
        return Relation(Sha(base.out.strip()) if base.rc == 0 and base.out.strip() else None, int(counts[0]), int(counts[1]))

    return _rev_memo(repo, ("relate", a, b), (a, b), compute)


def history(
    repo: RealRepo, revs: Sequence[str], not_on: Sequence[str], limit: int | None, patch_equivalent_to: str | None
) -> tuple[LogEntry, ...]:
    validate_revisions(*revs, *not_on, *([patch_equivalent_to] if patch_equivalent_to is not None else []))
    if patch_equivalent_to is not None and len(revs) != 1:
        msg = "patch_equivalent_to needs exactly one rev"
        raise ValueError(msg)

    def compute() -> tuple[LogEntry, ...]:
        cap = [] if limit is None else ["-n", str(limit)]
        scope = ["--not", *not_on] if not_on else []
        out = repo.run(repo.path, "log", "--format=%H%x1f%ct%x1f%s%x1f%b%x1e", *cap, *revs, *scope, "--").out
        rows = real_parse.parse_log(out)
        if patch_equivalent_to is None:
            return tuple(LogEntry(sha, ts, subject, body, None) for sha, ts, subject, body in rows)
        cherry = repo.run(repo.path, "cherry", "--", patch_equivalent_to, revs[0]).out.splitlines()
        pending = {line[2:].strip() for line in cherry if line.startswith("+ ")}
        return tuple(LogEntry(sha, ts, subject, body, sha not in pending) for sha, ts, subject, body in rows)

    key = ("history", tuple(revs), tuple(not_on), limit, patch_equivalent_to)
    return _rev_memo(repo, key, [*revs, *not_on, *([patch_equivalent_to] if patch_equivalent_to else [])], compute)


def branches(repo: RealRepo, prefix: str) -> tuple[tuple[str, Sha], ...]:
    def compute() -> tuple[tuple[str, Sha], ...]:
        out = repo.run(repo.path, "for-each-ref", "--format=%(refname)%00%(objectname)", "refs/heads/").out
        rows = (line.split("\0") for line in out.splitlines() if line)
        return tuple(sorted((name.removeprefix("refs/heads/"), Sha(sha)) for name, sha in rows))

    return tuple(
        row for row in real_cache.validated(repo, ("branches",), real_cache.heads_files(repo), compute) if row[0].startswith(prefix)
    )


def commit(repo: RealRepo, rev: str) -> Sha:
    """The commit ``rev`` names; ``MissingRevision`` when it names none."""
    validate_revisions(rev)
    done = repo.try_run(repo.path, "rev-parse", "--verify", "--end-of-options", f"{rev}^{{commit}}")
    if done.rc:
        error = unavailable(("rev-parse",), done)
        if "Needed a single revision" in done.err or "expected commit type" in done.err:
            raise MissingRevision(str(error))
        raise error
    return Sha(done.out.strip())


def tree(repo: RealRepo, rev: str) -> Tree | None:
    validate_revisions(rev)

    def resolve() -> Sha | None:
        if ":" in rev:  # ``rev:folder``: a suffix such as ``^{tree}`` would be read as part of the path
            if "\n" in rev:
                return None
            done = repo.run(repo.path, "cat-file", "--batch-check", stdin=f"{rev}\n")
            entry = real_parse.parse_cat_file_check(done.raw, rev)
            return entry[0] if entry is not None and entry[1] == "tree" else None
        for kind in ("commit", "tree"):
            done = repo.try_run(repo.path, "rev-parse", "--verify", "-q", "--end-of-options", f"{rev}^{{{kind}}}")
            if done.rc == 0 and done.out.strip():
                return Sha(done.out.strip())
        return None

    sha = _rev_memo(repo, ("resolve", rev), (rev,), resolve)
    if sha is None:
        return None

    def build() -> Tree:
        def lister() -> dict[str, tuple[str, Sha]]:
            listing = repo.run(repo.path, "ls-tree", "-r", "-z", sha).raw
            return real_parse.parse_ls_tree(listing.decode("utf-8", "surrogateescape"), sha)

        def reader(path: str) -> bytes | None:
            done = repo.try_run(repo.path, "cat-file", "blob", f"{sha}:{path}")
            return done.raw if done.rc == 0 else None

        return Tree(sha, lister, reader, batch=lambda paths: read_objects(repo, [f"{sha}:{p}" for p in paths]))

    return repo.memo(("tree", sha), build)


def read_regular(repo: RealRepo, rev: str, path: str) -> bytes | None:
    """Read only a regular entry from the resolved commit, refusing non-tree ancestors."""
    if why := unsafe_repo_path(path):
        raise ValueError(why)
    resolved = repo.commit(rev)
    current = resolved
    parts = path.split("/")
    for depth, part in enumerate(parts):
        listing = repo.run(repo.path, "--literal-pathspecs", "ls-tree", "-z", current, "--", part).raw
        entries = real_parse.parse_ls_tree_root(listing.decode("utf-8", "surrogateescape"), current)
        entry = entries.get(part)
        if entry is None:
            return None
        mode, current = entry
        if depth < len(parts) - 1:
            if mode != "040000":
                raise NotRegularFile(path, rev, resolved, mode)
        elif mode not in {"100644", "100755"}:
            raise NotRegularFile(path, rev, resolved, mode)
    return repo.run(repo.path, "cat-file", "blob", current).raw


def read_regular_many(repo: RealRepo, rev: str, paths: Sequence[str]) -> dict[str, bytes | None]:
    """Read regular entries in at most d + 2 Git calls for d path components; refuse in input order."""
    for path in paths:
        if why := unsafe_repo_path(path):
            raise ValueError(why)
    resolved = repo.commit(rev)
    if not paths:
        return {}
    entries, failures = _regular_entries(repo, rev, resolved, paths)
    blobs: dict[str, Sha] = {}
    for path in paths:
        if path in failures:
            break
        if (entry := entries.get(path)) is not None:
            blobs[path] = entry[1]
    contents: dict[str, bytes | GitUnavailable] = {}
    if blobs:
        names = list(dict.fromkeys(blobs.values()))
        done = repo.run(repo.path, "cat-file", "--batch", stdin="".join(f"{oid}\n" for oid in names))
        contents = real_parse.parse_cat_file_object_outcomes(done.raw, names, b"blob")
    result: dict[str, bytes | None] = {}
    for path in paths:
        if path in failures:
            raise failures[path]
        content = contents[blobs[path]] if path in blobs else None
        if isinstance(content, GitUnavailable):
            raise content
        result[path] = content
    return result


def _regular_entries(
    repo: RealRepo, rev: str, resolved: Sha, paths: Sequence[str]
) -> tuple[dict[str, tuple[str, Sha]], dict[str, GitUnavailable | NotRegularFile]]:
    listing = repo.run(repo.path, "--literal-pathspecs", "ls-tree", "-z", resolved).raw
    root = real_parse.parse_ls_tree_root(listing.decode("utf-8", "surrogateescape"), resolved)
    trees: dict[str, dict[str, tuple[str, Sha]] | GitUnavailable] = {}
    frontier: dict[str, tuple[dict[str, tuple[str, Sha]] | GitUnavailable, list[str]]] = {
        path: (root, path.split("/")) for path in dict.fromkeys(paths)
    }
    entries: dict[str, tuple[str, Sha]] = {}
    failures: dict[str, GitUnavailable | NotRegularFile] = {}
    while frontier:
        descend: dict[str, tuple[Sha, list[str]]] = {}
        for path, (tree_entries, parts) in frontier.items():
            if isinstance(tree_entries, GitUnavailable):
                failures[path] = tree_entries
                continue
            entry = tree_entries.get(parts[0])
            if entry is None:
                continue
            mode, oid = entry
            if len(parts) > 1 and mode == "040000":
                descend[path] = (oid, parts[1:])
            elif len(parts) > 1 or mode not in {"100644", "100755"}:
                failures[path] = NotRegularFile(path, rev, resolved, mode)
            else:
                entries[path] = entry
        names = list(dict.fromkeys(oid for oid, _ in descend.values() if oid not in trees))
        if names:
            done = repo.run(repo.path, "cat-file", "--batch", stdin="".join(f"{oid}\n" for oid in names))
            trees.update(real_parse.parse_cat_file_tree_outcomes(done.raw, names))
        frontier = {path: (trees[oid], parts) for path, (oid, parts) in descend.items()}
    return entries, failures


def read_objects(repo: RealRepo, names: Sequence[str]) -> list[bytes | None]:
    """Each blob ``names`` names (an id or ``rev:path``), in one ``cat-file --batch``; None for a missing or non-blob object.
    A name holding a newline, which the batch cannot carry (``-Z`` needs git 2.43), is read on its own."""
    plain = [n for n in names if "\n" not in n]
    found: dict[str, bytes | None] = {}
    if plain:
        done = repo.run(repo.path, "cat-file", "--batch", stdin="".join(f"{n}\n" for n in plain))
        found = dict(zip(plain, real_parse.parse_cat_file_batch(done.raw, len(plain)), strict=True))
    return [found[n] if n in found else _blob(repo, n) for n in names]


def _blob(repo: RealRepo, name: str) -> bytes | None:
    done = repo.try_run(repo.path, "cat-file", "blob", name)
    return done.raw if done.rc == 0 else None


def worktrees(repo: RealRepo, *, with_dirty: bool) -> tuple[WorktreeInfo, ...]:
    def compute() -> tuple[WorktreeInfo, ...]:
        rows = real_parse.parse_worktrees(repo.run(repo.path, "worktree", "list", "--porcelain", "-z").out)
        return tuple(WorktreeInfo(path, Sha(head) if head else None, branch, i == 0, None) for i, (path, head, branch) in enumerate(rows))

    found = repo.memo_until_write(("worktrees",), compute)
    if not with_dirty:
        return found
    return tuple(
        WorktreeInfo(w.path, w.head, w.branch, w.is_main, dirty(repo.worktree(w.path), None, ()).raw if w.path.exists() else None)
        for w in found
    )


# -- Worktree ---------------------------------------------------------------------------------------------
def health(wt: RealWorktree) -> Health:
    asked = wt.try_run("config", "--show-origin", "--get-regexp", _CONFIG_KEYS, pin=False)
    if asked.rc > 1 and (found := wt.repo.git_dir(wt.path)) is not None:
        # a core.worktree that points nowhere makes git die in setup: read the config file itself
        asked = wt.try_run(
            "config",
            "--file",
            str(real_env.common_of(found) / "config"),
            "--show-origin",
            "--get-regexp",
            _CONFIG_KEYS,
            pin=False,
        )
    cfg = real_parse.parse_config_origin(asked.out, wt.path)
    top = wt.try_run("rev-parse", "--show-toplevel", pin=False)
    per_worktree = cfg.get("extensions.worktreeconfig", ("", ""))[0].lower() == "true"
    if "core.worktree" in cfg:
        value, where = cfg["core.worktree"]
        detail = f"core.worktree={value} (set in {where})"
        return Health(ok=False, problem="worktree_redirected", detail=detail, set_in=Path(where), worktree_config=per_worktree)
    if cfg.get("core.bare", ("", ""))[0].lower() == "true":
        where = cfg["core.bare"][1]
        return Health(ok=False, problem="bare", detail=f"core.bare=true (set in {where})", set_in=Path(where), worktree_config=per_worktree)
    seen = top.out.strip() if top.rc == 0 else ""
    if not seen or Path(seen).resolve() != wt.path.resolve():
        detail = f"git's top level is {seen or '(none)'}, not {wt.path}"
        return Health(ok=False, problem="toplevel_mismatch", detail=detail, set_in=None, worktree_config=per_worktree)
    return Health(ok=True, problem=None, detail="", set_in=None, worktree_config=per_worktree)


def snapshot(wt: RealWorktree, base: str, *, inputs: Sequence[str] = ()) -> Snapshot:
    validate_revisions(base)
    repo = wt.repo
    text = wt.run(_NO_LOCK, "status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all").out
    state = real_parse.parse_status(text)
    # An input may name a directory whose ignored contents status never lists.
    # Rebuild when inputs are declared rather than cache an incomplete signature.
    key = real_cache.tree_key(wt.path, text, (*state.tracked, *state.untracked)) if repo.memoize and not inputs else None
    cached = repo.snapshots.get(str(wt.path))
    if key is not None and cached is not None and cached[0] == key:
        work = TreeId(str(cached[1]))
    else:
        work = _write_tree(wt, has_head=state.head is not None, inputs=inputs)
        if key is not None:
            repo.snapshots[str(wt.path)] = (key, work)
    names = [f"{base}^{{commit}}"] if state.head is None else ["HEAD^{tree}", f"{base}^{{commit}}"]
    seen = wt.try_run("rev-parse", *names)
    lines = seen.out.split()
    if seen.rc != 0 or len(lines) != len(names):
        raise unavailable(("rev-parse",), seen)
    base_tip = Sha(lines[-1])
    if state.head is None:
        return Snapshot(work, None, None, state.branch, base_tip, base_tip)
    merged = wt.try_run("merge-base", "--end-of-options", str(base_tip), "HEAD")
    mb = Sha(merged.out.strip()) if merged.rc == 0 and merged.out.strip() else base_tip
    return Snapshot(work, Sha(state.head), TreeId(lines[0]), state.branch, mb, base_tip)


def _write_tree(wt: RealWorktree, *, has_head: bool, inputs: Sequence[str]) -> TreeId:
    with tempfile.TemporaryDirectory() as folder:
        env = {"GIT_INDEX_FILE": str(Path(folder) / "index")}
        if has_head:
            wt.run("read-tree", "HEAD", env=env)
        wt.run("add", "-A", env=env)
        if inputs:
            wt.run("--literal-pathspecs", "add", "--force", "-A", "--", *inputs, env=env)
        return TreeId(wt.run("write-tree", env=env).out.strip())


def diff(wt: RealWorktree, a: str, b: str, *, include: tuple[str, ...], exclude: tuple[str, ...], cap: int | None) -> Diff:
    validate_revisions(a, b)

    def compute() -> Diff:
        scope = (
            ["--", *([f":(literal){p}" for p in include] or ["."]), *(f":(exclude,literal){p}" for p in exclude)]
            if include or exclude
            else []
        )
        common = ("--no-color", "--no-ext-diff", "--no-renames", a, b)
        changes = real_parse.parse_diff(wt.run("diff", "--raw", "--numstat", "-z", *common, *scope).out)
        if not changes:
            return Diff((), "", truncated=False)
        if cap == 0:
            return Diff(changes, "", truncated=True)
        patch = wt.run("diff", *common, *scope).out
        if cap is not None and len(patch) > cap:
            return Diff(changes, patch[:cap], truncated=True)
        return Diff(changes, patch, truncated=False)

    return _rev_memo(wt.repo, ("diff", a, b, include, exclude, cap), (a, b), compute)


def dirty(wt: RealWorktree, base: str | None, ignored_under: tuple[str, ...]) -> Dirty:
    validate_revisions(*([base] if base is not None else []))
    status = wt.run(_NO_LOCK, "status", "--porcelain=v2", "-z", "--untracked-files=all", "--no-renames").raw
    state = real_parse.parse_status(status.decode("utf-8", "surrogateescape"))
    ignored_by_base = _base_ignored(wt, base, state.untracked) if base is not None and state.untracked else frozenset()
    ignored: tuple[str, ...] = ()
    if ignored_under:
        listed = wt.run(
            "--literal-pathspecs", "ls-files", "-z", "-t", "--full-name", "-o", "-i", "--exclude-standard", "--", *ignored_under
        ).raw
        ignored = tuple(sorted(entry.path for entry in real_parse.parse_ls_files(listed.decode("utf-8", "surrogateescape"), {"?"})))
    return Dirty(state.tracked, state.untracked, ignored_by_base, ignored)


def _base_ignored(wt: RealWorktree, base: str, untracked: Sequence[str]) -> frozenset[str]:
    rules = _rev_memo(wt.repo, ("ignore-rules", base), (base,), lambda: _base_rules(wt, base))
    if not rules:
        return frozenset()
    with tempfile.TemporaryDirectory() as folder:
        rules_file = Path(folder) / "rules"
        rules_file.write_text("\n".join(rules) + "\n", encoding="utf-8", errors="surrogateescape")
        done = wt.try_run(
            "-c",
            f"core.excludesFile={rules_file}",
            "check-ignore",
            "--no-index",
            "--stdin",
            "-z",
            stdin="\0".join(untracked) + "\0",
        )
    if done.rc not in (0, 1):
        raise unavailable(("check-ignore",), done)
    return frozenset(p for p in done.raw.decode("utf-8", "surrogateescape").split("\0") if p)


def _base_rules(wt: RealWorktree, base: str) -> tuple[str, ...]:
    tree = wt.repo.tree(base)
    if tree is None:
        msg = f"git ls-tree: missing revision {base}"
        raise MissingRevision(msg)
    texts: dict[str, str] = {}
    for path in (p for p in tree.files if ignore_rules.is_ignore_file(p)):
        shown = wt.try_run("cat-file", "blob", f"{tree.sha}:{path}")
        if shown.rc == 0:
            texts[path] = shown.raw.decode("utf-8", "surrogateescape")
    return tuple(ignore_rules.flatten(texts))


def landed(wt: RealWorktree, base: str, title_suffix: str) -> Sha | None:
    validate_revisions(base)
    done = wt.try_run("log", "-1", "--format=%H%x1f%s")
    if done.rc != 0 or "\x1f" not in done.out:
        return None
    tip, _, subject = done.out.strip("\n").partition("\x1f")
    if not subject.endswith(title_suffix):
        return None
    return Sha(tip) if wt.repo.relate(tip, base).ahead == 0 else None


def grep_tracked(wt: RealWorktree, term: str) -> tuple[str, ...]:
    done = wt.try_run("grep", "-w", "-I", "-l", "-z", "-F", "-e", term)
    if done.rc not in (0, 1):
        raise unavailable(("grep",), done)
    return tuple(sorted(p for p in done.out.split("\0") if p))
