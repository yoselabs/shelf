from __future__ import annotations

import fnmatch
import json
import logging
import re
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

import stream_proc

from blueprint import code_files
from blueprint.console_scripts import console_scripts
from blueprint.model import Sub, as_strs, check_each, failing, is_skipped, not_applicable, passing
from blueprint.tools import direct_scripts, uv, uv_interpreter

if TYPE_CHECKING:
    from blueprint.model import Context, Finding

_HELP_ID = "stack.python-uv.cli-help-tested"
_HELP_STATEMENT = "every console script and directly run script has a test that runs it with --help (ADR 0025)"
_TESTS = re.compile(r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$)")


def _direct_scripts(ctx: Context, files: list[str]) -> list[str]:
    found = []
    unparsed: list[tuple[str, str]] = []
    reasons: list[str] = []
    for rel in code_files.authored(files, ctx.repo):
        if _TESTS.search(rel) or is_skipped(rel, ctx.profile.ignore):
            continue
        text = ctx.read(rel) or ""
        try:
            direct = direct_scripts.direct(rel, text)
        except (SyntaxError, ValueError) as exc:
            unparsed.append((rel, text))
            reasons.append(f"{rel}: {exc}")
            continue
        if direct:
            found.append(rel)
    if unparsed:
        refused = f"cannot parse direct scripts: {reasons[0]}"
        interpreter = uv_interpreter.of_the_repo(ctx.repo, refused)
        worker = "import sys; sys.path.insert(0, sys.argv[1]); from blueprint.tools.direct_scripts import answer; answer()"
        done = stream_proc.completed(
            [interpreter.path, "-I", "-c", worker, str(Path(__file__).parents[3])],
            input=json.dumps(unparsed),
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        if done.returncode:
            message = f"{refused}; {interpreter.version} also refused: {done.stderr.strip()}"
            raise ValueError(message)
        logging.getLogger(__name__).warning("%s; judged %s file(s) with %s", refused, len(unparsed), interpreter.version)
        decoded = json.loads(done.stdout)
        target_files = as_strs(decoded)
        if not isinstance(decoded, list) or len(target_files) != len(decoded):
            message = f"{refused}; {interpreter.version} returned invalid direct-script evidence"
            raise ValueError(message)
        found += target_files
    return found


_QUOTED_GLOB = re.compile(r"""["']([^"'\s]*\*[^"'\s]*)["']""")


def _dotted(rel: str) -> str:
    name = rel.removesuffix(".py").removeprefix("src/").replace("/", ".")
    return name.removesuffix(".__main__").removesuffix(".__init__")


def _credits(rel: str, text: str, tested_modules: set[str]) -> bool:
    stem, dotted = PurePosixPath(rel).stem, _dotted(rel)
    if rel in text:
        return True
    names = "|".join(re.escape(n) for n in {stem, dotted})
    if re.search(rf"[\"']({names})(\.py)?[\"']|(?<![\w.-])({names})\.py(?![\w])|-m\s+({names})(?![\w.])", text):
        return True
    if any(fnmatch.fnmatch(rel, g) for g in _QUOTED_GLOB.findall(text)):
        return True
    return any(dotted == m or m.startswith(f"{dotted}.") or dotted.startswith(f"{m}.") for m in tested_modules)


def _help_tested(ctx: Context) -> Finding:
    scripts = console_scripts(ctx)
    listed = ctx.listing()
    if listed is None:
        return ctx.not_a_repository() if scripts else not_applicable("no [project.scripts] in pyproject.toml")
    initialized_tracker = (ctx.git("rev-list", "--count", "HEAD") or "").strip() == "1" and (
        ctx.git("log", "-1", "--format=%s") or ""
    ).strip() == "bd init: initialize beads issue tracking"
    paths = listed.visible if initialized_tracker or not ctx.git("rev-parse", "--verify", "HEAD") else listed.tracked
    files = sorted(p for p in paths if p.endswith(".py"))
    direct = _direct_scripts(ctx, files)
    if not scripts and not direct:
        return not_applicable("no [project.scripts] in pyproject.toml and no directly run script that parses arguments")
    tests = [t for rel in files if _TESTS.search(rel) and "--help" in (t := ctx.read(rel) or "")]
    tested = {
        name: module
        for name, module in scripts.items()
        if any(re.search(rf"[\"'\s/]{re.escape(name)}[\"'\s]", t) or module in t for t in tests)
    }
    untested = [name for name in scripts if name not in tested]
    open_ = [rel for rel in direct if not any(_credits(rel, t, set(tested.values())) for t in tests)]
    excused = [rel for rel in open_ if ctx.excused(_HELP_ID, rel) is not None]
    untested += [rel for rel in open_ if rel not in excused]
    if untested:
        return failing(
            f"no test runs {', '.join(untested)} with --help (only tracked test files are read: `git add` a new one)",
            "add a scenario per console script and per directly run script: `<script> --help` exits 0, prints its usage "
            "and changes nothing (no server started, no file written); an unknown flag exits 2 (ADR 0025)",
        )
    note = f"; {len(excused)} excused by override: {', '.join(excused)}" if excused else ""
    return passing(f"{len(scripts)} console script(s) and {len(direct)} directly run script(s), each run with --help by a test{note}")


@check_each(_HELP_ID, _HELP_STATEMENT, applies=uv.on_python_uv, applies_when=uv.ON_PYTHON_UV, layer="stack")
def cli_parse(ctx: Context) -> list[Sub]:
    return [Sub("stack/python-uv", _HELP_ID, _HELP_STATEMENT, _help_tested(ctx))]
