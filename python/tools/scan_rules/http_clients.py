from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from gate_runner_python.graph import member_paths

if TYPE_CHECKING:
    from pathlib import Path

_CLIENTS = {"Client", "AsyncClient"}

_SOURCE_OWNERS = ("mcp-call/src/", "verbs/src/")
_TEST_FILES = {
    "any-local-service/tests/test_serve.py": "legitimate: verifies real loopback serving, discovery and lifespan cleanup",
    "any-local-service/tests/test_health.py": "legitimate: observes staged readiness over a real loopback socket",
    "any-local-service/tests/test_once.py": "legitimate: observes late ASGI transport errors through an in-process client",
    "async-scope/tests/test_asgi.py": "legitimate: drives serve_asgi over a local socket",
    "asgi-gate/tests/test_asgi_gate.py": "legitimate: in-process ASGI transport",
    "asgi-gate/tests/test_host_gate.py": "legitimate: in-process ASGI transport",
    "verbs/tests/test_api.py": "legitimate: in-process ASGI transport over the projected routes",
    "verbs/tests/test_parity.py": "legitimate: in-process ASGI transport over the app's api surface",
    "verbs/tests/test_review_fixes.py": "legitimate: in-process ASGI transport over the app's api surface",
    "verbs/tests/test_api_policy.py": "legitimate: in-process ASGI transport over the app's api surface",
    "verbs/tests/test_surfaces.py": "legitimate: in-process ASGI transport over the app's api surface",
    "verbs/tests/test_api_regressions.py": "legitimate: in-process ASGI transport over the projected routes",
    "verbs/src/verbs/testing_stale304.py": "legitimate: a test helper, in-process ASGI transport over the projected routes",
}


def _imports_httpx_names(tree: ast.Module) -> set[str]:
    return {
        a.asname or a.name
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.module == "httpx"
        for a in n.names
        if a.name in _CLIENTS
    }


def bare_client_files(packages: Path) -> set[str]:
    found: set[str] = set()
    files = {
        f"{owner}/{path.relative_to(packages / directory).as_posix()}": path
        for owner, directory in member_paths(packages).items()
        for path in sorted((packages / directory).rglob("*.py"))
    }
    for rel, path in sorted(files.items()):
        if "/src/" not in rel and "/tests/" not in rel:
            continue
        tree = ast.parse(path.read_text())
        direct = _imports_httpx_names(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute) and func.attr in _CLIENTS and isinstance(func.value, ast.Name) and func.value.id == "httpx"
            ) or (isinstance(func, ast.Name) and func.id in direct):
                found.add(rel)
    return found


def violations(packages: Path) -> set[str]:
    return {rel for rel in bare_client_files(packages) if not rel.startswith(_SOURCE_OWNERS) and rel not in _TEST_FILES}


def stale_entries(packages: Path) -> set[str]:
    return set(_TEST_FILES) - bare_client_files(packages)


def missing_owners(packages: Path) -> list[str]:
    built = bare_client_files(packages)
    return [owner for owner in _SOURCE_OWNERS if not any(rel.startswith(owner) for rel in built)]


def reasons_are_stated() -> bool:
    return all(reason.startswith("legitimate: ") for reason in _TEST_FILES.values())
