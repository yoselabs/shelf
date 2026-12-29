from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from gate_runner_python.graph import member_paths

_ROOT = Path(__file__).resolve().parent.parent
_OWNER = "any_ttl_cache"
_DML = re.compile(
    r"^\s*(?:SELECT\b.+?\bFROM\b|INSERT\b(?:\s+OR\s+\w+)?\s+INTO\b|UPDATE\b.*?\bSET\b|DELETE\s+FROM\b)",
    re.IGNORECASE | re.DOTALL,
)
_EXPIRY = re.compile(r"expir", re.IGNORECASE)


def _offending_statements(source: str) -> list[str]:
    tree = ast.parse(source)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }
    found: list[str] = []
    for node in ast.walk(tree):
        if id(node) in docstrings:
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and _DML.match(node.value) and _EXPIRY.search(node.value):
            found.append(node.value)
        elif isinstance(node, ast.JoinedStr):
            text = "".join(part.value for part in node.values if isinstance(part, ast.Constant) and isinstance(part.value, str))
            if _DML.match(text) and _EXPIRY.search(text):
                found.append(text)
    return found


@pytest.mark.slow(budget=60, reason="Parses and walks every package source AST to find SQL expiry ownership violations.")
def test_sql_on_an_expiry_column_lives_only_in_the_ttl_cache_package() -> None:
    sources = [p for directory in member_paths(_ROOT).values() for p in (_ROOT / directory / "src").rglob("*.py") if _OWNER not in p.parts]
    assert sources, "no package sources found; the walk is vacuous"
    offenders = {str(p.relative_to(_ROOT)): hits for p in sources if (hits := _offending_statements(p.read_text(encoding="utf-8")))}
    assert not offenders, (
        f"SQL on an expiry column outside {_OWNER}; use any_ttl_cache.TtlTable for the read, write and eviction:\n  "
        + "\n  ".join(f"{path}: {hits}" for path, hits in offenders.items())
    )


def test_the_rule_flags_the_shapes_the_two_caches_used_to_hand_write() -> None:
    assert _offending_statements('q = "DELETE FROM llm_cache WHERE expires_at <= ?"')
    assert _offending_statements('q = "SELECT body FROM cache WHERE url = ? AND expires_at > ?"')
    assert _offending_statements('q = "INSERT OR REPLACE INTO c (k, expires_at) VALUES (?, ?)"')
    assert _offending_statements('q = f"DELETE FROM {t} WHERE expires_at <= ?"')
    assert _offending_statements('q = "UPDATE c SET expires_at = ? WHERE k = ?"')
    assert _offending_statements('q = f"UPDATE {t} SET expires_at = ? WHERE k = ?"')
    assert _offending_statements('q = "SELECT body\\nFROM cache WHERE expires_at > ?"')


def test_the_rule_leaves_ddl_and_unrelated_sql_to_the_callers() -> None:
    assert not _offending_statements('s = "CREATE TABLE IF NOT EXISTS c (k TEXT, expires_at INTEGER NOT NULL)"')
    assert not _offending_statements('q = "SELECT COUNT(*) FROM llm_cache"')
    assert not _offending_statements('doc = "Entries expire after ttl_s"')
    assert not _offending_statements('message = "delete files or use blueprint exception --expires <date>"')
    assert not _offending_statements('message = f"delete the repo recipe or use --expires {date}"')
    assert not _offending_statements('def f():\n    """Delete the expired rows."""\n')
