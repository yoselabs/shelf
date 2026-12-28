from __future__ import annotations

from pathlib import Path

import vulture
from gate_runner_python.graph import member_paths

_KINDS = {"function", "method", "class", "attribute", "variable", "property"}

_ALLOWED = {
    "packages/a2effect/src/a2effect/errors.py:_abstract": "kept: read by string key, cls.__dict__.get('_abstract'), not inherited",
    "packages/any-net/src/any_net/probe.py:_StoredProbe": "kept: named in a quoted cast(), which vulture does not read",
    "packages/any-pipeline/src/any_pipeline/stage.py:_input_is_invariant": "kept: never called, its signature makes `I` invariant",
    "packages/any-stt/src/any_stt/format.py:_StoredTranscript": "kept: named in a quoted cast(), which vulture does not read",
    "packages/mutation-prune/src/mutation_prune/mutants.py:_LibcstBlock": "kept: named in a quoted cast(), which vulture does not read",
    "packages/mutation-prune/src/mutation_prune/mutants.py:_LibcstClassDef": "kept: named in a quoted cast(), which vulture does not read",
    "packages/stream-proc/src/stream_proc/hold.py:_try_wait": "kept: overrides Popen._try_wait, which CPython's own poll and wait call",
}


def _dead_private_names(root: Path) -> dict[str, int]:
    scan = vulture.Vulture()
    scan.scavenge([str(p) for p in (*(root / directory / "src" for directory in member_paths(root).values()), root / "tools")])
    return {
        f"{Path(item.filename).resolve().relative_to(root.resolve()).as_posix()}:{item.name}": item.first_lineno
        for item in scan.get_unused_code(min_confidence=60)
        if item.typ in _KINDS and item.name.startswith("_") and not item.name.startswith("__")
    }


def scan(root: Path) -> list[str]:
    found = _dead_private_names(root)
    problems = [
        f"{key} (line {line}): dead private code: delete it, or add a reasoned row for a reader vulture cannot see"
        for key, line in sorted(found.items())
        if key not in _ALLOWED
    ]
    problems += [f"{key}: no longer reported dead; delete its row" for key in sorted(_ALLOWED) if key not in found]
    problems += [f"{key}: a row's reason starts with `kept:`" for key, reason in sorted(_ALLOWED.items()) if not reason.startswith("kept:")]
    return problems


def test_a_planted_dead_private_function_is_found_and_a_used_or_public_one_is_not(tmp_path: Path) -> None:
    module = tmp_path / "packages" / "pkg" / "src" / "pkg" / "mod.py"
    module.parent.mkdir(parents=True)
    (tmp_path / "tools").mkdir()
    module.write_text("def _dead(): ...\ndef _used(): ...\ndef public(): ...\nvalue = _used()\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers=["packages/*"]\n')
    (tmp_path / "packages/pkg/pyproject.toml").write_text('[project]\nname="pkg"\n')
    assert list(_dead_private_names(tmp_path)) == ["packages/pkg/src/pkg/mod.py:_dead"]
