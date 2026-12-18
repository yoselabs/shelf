"""`stack.python-uv.bdd-rows-collected`: every scenario and Examples row in a `.feature` file has a collected pytest-bdd test (shelf-wvf6).

Why it exists: a repo bumped to pytest-bdd 9 and one Examples row (a `colour` cut expecting `invalid_argument`) failed that had passed
under 8. Reproduced 2026-12-01 with a consumer repo at pytest-bdd 8.1.0: that row was collected, ran with its own value (the docstring
placeholder was substituted) and passed. So 8 did not drop or merge it, and this row would not have caught that bug: the cause was
in step resolution or the assertion, which nothing here reads. What this row does catch is the sibling failure, a row that never runs:
a `.feature` no `scenarios()` / `@scenario` binds, a scenario a module forgot. pytest-bdd keeps rows with equal values (ids `red-ok0`,
`red-ok1`), so duplicates are not a gap.

How: parse the features for the number of tests each scenario must yield (1, or one per Examples data row), have the repo's pytest list
what it collects with a tiny plugin that reports each item's feature file and scenario name, and compare per (file, scenario name).

Limits (stated, not hidden):
- audit only: it starts the repo's pytest (`uv run --frozen python -m pytest --collect-only`), which imports every test module;
- a collection error or an unknown pytest-bdd internal gives `not checked`, never a pass;
- it proves a row has *a* test, not that the test asserts anything true;
- a feature outside the repo, or a Gherkin shape the line parser misreads (a `|` line inside a docstring is skipped; tags, `Rule:` and
  `Background:` are ignored), can be miscounted: the evidence names the scenario so the owner can see it.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.model import FixedBy, check, failing, not_applicable, not_checked, passing

if TYPE_CHECKING:
    from blueprint.model import Context, Finding, Profile

_ID = "stack.python-uv.bdd-rows-collected"
_STATEMENT = "every scenario and Examples row of a .feature file is collected as a pytest-bdd test"
_PLUGIN = "bdd_rows_plugin"
_OUT = "BLUEPRINT_BDD_ROWS_OUT"

# Runs inside the repo's pytest (a different interpreter: stdlib only). pytest-bdd 8 tags the test function `__scenario__`;
# 9 keeps the template in a registry keyed by the function.
_PLUGIN_SOURCE = (
    '''\
import json
import os


def _scenario(func):
    found = getattr(func, "__scenario__", None)
    if found is not None:
        return found.feature.filename, found.name
    from pytest_bdd.scenario import scenario_wrapper_template_registry as registry

    found = registry.get(func)
    return None if found is None else (found.feature.filename, found.name)


def pytest_collection_modifyitems(items):
    rows = []
    for item in items:
        func = getattr(item, "obj", None)
        if func is None:
            continue
        try:
            found = _scenario(func)
        except Exception:
            found = None
        if found is not None:
            rows.append(list(found))
    with open(os.environ["'''
    + _OUT
    + """"], "w", encoding="utf-8") as out:
        json.dump(rows, out)
"""
)

_SCENARIO = re.compile(r"^(?:Scenario Outline|Scenario Template|Scenario|Example)\s*:\s*(.*?)\s*$")
_OUTLINES = ("Scenario Outline", "Scenario Template")
_EXAMPLES = re.compile(r"^(?:Examples|Scenarios)\s*:")
_BLOCK = re.compile(r"^(?:Feature|Rule|Background)\s*:")


def _on_python_uv(profile: Profile) -> bool:
    return "python-uv" in profile.stacks


def expected(text: str) -> Counter[str]:
    """Tests each scenario of one feature file must yield, by scenario name: one, or one per Examples data row."""
    wanted: Counter[str] = Counter()
    name: str | None = None
    in_table = False
    header_seen = False
    fenced = ""
    for raw in text.splitlines():
        line = raw.strip()
        if fenced:
            fenced = "" if line.startswith(fenced) else fenced
            continue
        if line.startswith(('"""', "```")):
            fenced = line[:3]
            continue
        if not line or line.startswith(("#", "@")):
            continue
        scenario = _SCENARIO.match(line)
        if scenario:
            name, in_table, header_seen = scenario.group(1), False, False
            if line.split(":", 1)[0] not in _OUTLINES:
                wanted[name] += 1
        elif _EXAMPLES.match(line):
            in_table, header_seen = True, False
        elif _BLOCK.match(line):
            name, in_table = None, False
        elif line.startswith("|"):
            if in_table and name is not None and header_seen:
                wanted[name] += 1
            header_seen = True
        else:
            in_table = False  # a step line ends the table
    return wanted


def _collect(ctx: Context) -> list[tuple[str, str]] | str:
    """(feature path, scenario name) of every collected pytest-bdd item, or why pytest could not say."""
    with tempfile.TemporaryDirectory() as tmp:
        plugin_dir, out = Path(tmp), Path(tmp) / "rows.json"
        (plugin_dir / f"{_PLUGIN}.py").write_text(_PLUGIN_SOURCE, encoding="utf-8")
        env = {**ctx.env, _OUT: str(out), "PYTHONPATH": str(plugin_dir)}
        folder = ctx.path(ctx.py_folder())
        done = ctx.run(
            "uv", "run", "--frozen", "python", "-m", "pytest", "--collect-only", "-q", "-p", _PLUGIN, "-p", "no:cacheprovider",
            cwd=folder, env=env, timeout=300,
        )  # fmt: skip
        if done is None:
            return "`uv run pytest --collect-only` did not run (uv missing or timed out)"
        if not out.is_file():
            tail = (done.stdout + done.stderr).strip().splitlines()[-3:]
            return f"pytest collected nothing it could report (exit {done.returncode}): {' | '.join(tail)}"
        if done.returncode not in (0, 5):
            return f"pytest failed to collect (exit {done.returncode}): {' | '.join((done.stdout + done.stderr).strip().splitlines()[-3:])}"
        rows = json.loads(out.read_text(encoding="utf-8"))
    return [(str(f), str(n)) for f, n in rows]


@check(_ID, _STATEMENT, audit_only=True, applies=_on_python_uv, layer="stack")
def judge(ctx: Context) -> Finding:
    """Fail on a scenario or Examples row that has fewer collected tests than the feature file states."""
    features = sorted(p for p in ctx.repo.rglob("*.feature") if ".git" not in p.parts and ".venv" not in p.parts)
    if not features:
        return not_applicable("no .feature file")
    collected = _collect(ctx)
    if isinstance(collected, str):
        return not_checked(collected, "fix the collection error, then re-run the audit")
    have: Counter[tuple[str, str]] = Counter((str(Path(f).resolve()), n) for f, n in collected)
    missing: list[str] = []
    total = 0
    for feature in features:
        for name, count in expected(
            feature.read_text(encoding="utf-8", errors="replace")
        ).items():  # lossy-ok: parse: counted lines only, never stored
            total += count
            short = have[(str(feature.resolve()), name)]
            if short < count:
                missing.append(f"{feature.relative_to(ctx.repo).as_posix()} `{name}`: {count - short} of {count} without a test")
    if not missing:
        return passing(f"all {total} scenarios and Examples rows in {len(features)} feature files are collected")
    remedy = "bind the feature (`scenarios(...)` or `@scenario`) in a test module, or delete the scenario or row it covers"
    return failing("; ".join(missing), remedy, FixedBy.OWNER)
