"""`blueprint gate render` over a covering set of combinations (every three values together) of its optional parts and the repo's justfile.

Each render test picks its parts by hand, so a defect that only shows when two parts meet stayed unseen: `guards.just` lost its
final newline only without a release gate (0.36.0), and `check-all` vanished only when the repo's own recipe needed it. Here a
covering set of the product is rendered and written, and just itself judges the result: it parses the gate (an unknown recipe or a broken
import fails), and `just --fmt --check` passes on every file. Text rules no runner checks: one final newline, no placeholder left.
"""

from __future__ import annotations

import itertools
import re
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import render
from blueprint.testing import Repo

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

pytestmark = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")

_PACKAGE = '{"name":"ui","scripts":{"test":"vitest run"},"devDependencies":{"vitest":"1"}}'
_NODE_CONFIG = {"biome.json": "{}", "tsconfig.json": "{}", "knip.json": "{}", ".dependency-cruiser.cjs": "module.exports = {}"}
_PROTECTED = '\n[[protected]]\npath = "rules/*.json"\nmay = "its own change"\nstop = "any other diff"\n'
_GENERATED = '\n[[tool.blueprint.gate.generated]]\nname = "gen"\ncommand = "python3 gen.py {out}"\noutputs = ["gen"]\n'
# The repo's own justfile beside the rendered imports: nothing, a recipe that needs the release gate, a module that calls a
# release-only recipe through just.
_OWN = {
    "plain": "",
    "check-all": "tag: check-all\n    git tag v1\n",
    "mod": "mod ops\n",
}
_PLACEHOLDER = re.compile(r"@[A-Z_]+@")
_CALLED = re.compile(r"^\s+just ([\w-]+)", re.MULTILINE)

AXES = {
    "release": (False, True),
    "size": (False, True),
    "protected": (False, True),
    "node": ("none", ".", "ui"),
    "images": (False, True),
    "workflows": (False, True),
    "generated": (False, True),
    "own": tuple(_OWN),
}


def _covering(axes: Mapping[str, tuple[object, ...]], strength: int) -> list[dict[str, object]]:
    """Few combinations, every value of every `strength` axes together at least once.

    The defects this test hunts are parts meeting (the final newline only without a release gate; `check-all` only with an own
    recipe that needs it), and one axis can mask another (an own recipe that needs `check-all` turns the release gate on), so
    pairs alone miss a defect: 3-wise caught it, where the full product (576 renders, a dozen just launches each) only repeated it.
    Greedy: take, again and again, the product row that covers the most tuples not yet covered. Deterministic.
    """
    names = list(axes)
    rows = list(itertools.product(*axes.values()))
    groups = list(itertools.combinations(range(len(names)), strength))

    def tuples(row: tuple[object, ...]) -> set[tuple[tuple[int, object], ...]]:
        return {tuple((i, row[i]) for i in group) for group in groups}

    owed = set().union(*(tuples(row) for row in rows))
    chosen: list[dict[str, object]] = []
    while owed:
        best = max(rows, key=lambda row: len(tuples(row) & owed))
        owed -= tuples(best)
        chosen.append(dict(zip(names, best, strict=True)))
    return chosen


STRENGTH = 3
COMBINATIONS = _covering(AXES, STRENGTH)


def _repo(root: Path, bin_dir: Path, combo: Mapping[str, object]) -> Repo:
    repo = Repo.create(root, bin_dir)
    pyproject = '[project]\nname = "x"\nversion = "0"\n'
    pyproject += "\n[tool.blueprint.gate]\nrelease-gate = true\n" if combo["release"] else ""
    pyproject += "\n[tool.shelf-size]\ncode-file = 300\nfunction = 40\ntest-file = 500\n" if combo["size"] else ""
    pyproject += _GENERATED if combo["generated"] else ""
    repo.write("pyproject.toml", pyproject)
    repo.write("uv.lock", "")
    if combo["protected"]:
        repo.write(".config/blueprint.toml", _PROTECTED)
    if (folder := str(combo["node"])) != "none":
        prefix = "" if folder == "." else f"{folder}/"
        repo.write(f"{prefix}package.json", _PACKAGE)
        repo.write(f"{prefix}pnpm-lock.yaml", "")
        repo.declare_module(folder)
        for name, text in _NODE_CONFIG.items():
            repo.write(f"{prefix}{name}", text)
    if combo["images"]:
        repo.write("Dockerfile", "FROM python:3.12-slim@sha256:" + "a" * 64 + "\n")
    if combo["workflows"]:
        repo.write(".github/workflows/ci.yml", "on: push\njobs: {}\n")
    if own := _OWN[str(combo["own"])]:
        repo.write("justfile", own)
    if combo["own"] == "mod":
        repo.write("ops/mod.just", "ship:\n    just test-all\n")
    repo.commit()
    return repo


def _just(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["just", *args], cwd=repo.root, capture_output=True, text=True, check=False, timeout=60)


@pytest.mark.slow(
    budget=120,
    reason="every triple of the optional parts' values, each rendered, written and parsed by just (a dozen just launches each)",
)
def test_every_combination_renders_a_gate_just_accepts(tmp_path: Path) -> None:
    formatted: dict[str, str] = {}  # rendered text -> just's complaint ("" when `just --fmt --check` passes): parts repeat a lot
    problems: list[str] = []
    for n, combo in enumerate(COMBINATIONS):
        (tmp_path / f"c{n}").mkdir()
        repo = _repo(tmp_path / f"c{n}" / "repo", tmp_path / f"c{n}" / "bin", combo)
        render.write(repo.root)
        label = ", ".join(f"{k}={v}" for k, v in combo.items())
        just_files = sorted(p for p in repo.root.rglob("*") if p.is_file() and (p.suffix == ".just" or p.name == "justfile"))
        for path in just_files:
            text = path.read_text()
            rel = path.relative_to(repo.root).as_posix()
            if not text.endswith("\n") or text.endswith("\n\n"):
                problems.append(f"{label}: {rel} does not end in exactly one newline")
            if found := _PLACEHOLDER.findall(text):
                problems.append(f"{label}: {rel} keeps placeholder(s) {sorted(set(found))}")
            if text not in formatted:
                done = _just(repo, "--fmt", "--check", "--justfile", rel)
                formatted[text] = "" if done.returncode == 0 else (done.stderr or done.stdout).strip()[:300]
            if formatted[text]:
                problems.append(f"{label}: `just --fmt --check` fails on {rel}: {formatted[text]}")
        parsed = _just(repo, "--summary")
        if parsed.returncode != 0:
            problems.append(f"{label}: just refuses the gate: {parsed.stderr.strip()[:300]}")
        # A recipe the repo's own files call through just (`just test-all` in a body) is shell to the parser: ask for each one.
        own_text = "\n".join(p.read_text() for p in (repo.root / "justfile", repo.root / "ops/mod.just") if p.is_file())
        missing = [c for c in sorted(set(_CALLED.findall(own_text))) if _just(repo, "--show", c).returncode != 0]
        problems.extend(f"{label}: the repo calls `just {c}`, which the render left out" for c in missing)
        shutil.rmtree(tmp_path / f"c{n}")
    assert not problems, f"{len(problems)} problem(s):\n" + "\n".join(problems[:20])


def test_the_combinations_cover_every_triple_of_values_and_are_few() -> None:
    names = list(AXES)
    covered = {tuple((n, c[n]) for n in group) for c in COMBINATIONS for group in itertools.combinations(names, STRENGTH)}
    owed = {
        tuple(zip(group, values, strict=True))
        for group in itertools.combinations(names, STRENGTH)
        for values in itertools.product(*(AXES[n] for n in group))
    }
    assert owed <= covered
    assert len(COMBINATIONS) < 150
