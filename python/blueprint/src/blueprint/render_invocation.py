from __future__ import annotations

from blueprint import gate_py


def _project_name(folder: str) -> str:
    return "root" if folder == "." else folder


def label_flags(steps: list[str], whole: list[str], owners: dict[str, str]) -> str:
    if len(set(owners.values())) <= 1:
        return ""
    whole_of = {w: s for s, w in zip(steps, whole, strict=False)}
    out = []
    for name in dict.fromkeys([*steps, *whole]):
        folder = owners.get(whole_of.get(name, name))
        out.append(f"--label {name}={_project_name(folder) if folder else 'repo'}:{name} ")
    return "--invoked-from {{ invocation_directory() }} " + "".join(out)


def test_flags(steps: list[str]) -> str:
    tests: list[str] = []
    checks: list[str] = []
    for step in steps:
        name = step.rsplit("::", 1)[-1].removesuffix("-all")
        name = gate_py.root_step_name(name)
        if name in {"test", "ui-test", "shell-test"}:
            tests.append(step)
        elif name in {"lint", "lint-changed", "typecheck", "types"} or name.endswith(("-lint", "-types", "-typecheck")):
            checks.append(step)
    return "".join(f"--test-step {name} " for name in tests) + "".join(f"--static-step {name} " for name in checks)
