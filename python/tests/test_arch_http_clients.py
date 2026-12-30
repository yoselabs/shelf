from pathlib import Path

import pytest

from tools.scan_rules import http_clients, scan_rules
from tools.scan_rules.http_clients import bare_client_files, violations


def _plant(tmp_path: Path, rel: str, source: str) -> set[str]:
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    path.write_text(source)
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["*"]\n')
    (tmp_path / rel.split("/", 1)[0] / "pyproject.toml").write_text('[project]\nname = "fixture"\n')
    return violations(bare_client_files(tmp_path))


def test_planted_module_attribute_client_fails(tmp_path: Path) -> None:
    assert _plant(tmp_path, "pkg/src/pkg/m.py", "import httpx\nc = httpx.Client()\n") == {"pkg/src/pkg/m.py"}


def test_planted_from_import_async_client_fails(tmp_path: Path) -> None:
    assert _plant(tmp_path, "pkg/src/pkg/m.py", "from httpx import AsyncClient as A\nc = A(timeout=1)\n") == {"pkg/src/pkg/m.py"}


def test_planted_client_in_an_owner_passes(tmp_path: Path) -> None:
    assert _plant(tmp_path, "mcp-call/src/mcp_call/m.py", "import httpx\nc = httpx.Client()\n") == set()


def test_a_client_named_in_a_string_or_unrelated_call_passes(tmp_path: Path) -> None:
    source = 'import httpx\nX = "httpx.Client()"\ndef f(client: httpx.Client) -> None:\n    other.Client()\n'
    assert _plant(tmp_path, "pkg/src/pkg/m.py", source) == set()


def test_one_inventory_retains_all_http_verdicts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http_clients, "_TEST_FILES", {"pkg/tests/old.py": "missing reason"})
    monkeypatch.setattr(http_clients, "_SOURCE_OWNERS", ("mcp-call/src/", "verbs/src/"))
    calls: list[Path] = []

    def inventory(root: Path) -> set[str]:
        calls.append(root)
        return {"pkg/src/pkg/m.py", "mcp-call/src/mcp_call/m.py"}

    monkeypatch.setattr(http_clients, "bare_client_files", inventory)
    assert scan_rules.SCANS["http-clients"](tmp_path) == [
        "bare httpx client outside mcp-call/verbs: use http-fetch or list it with a reason: pkg/src/pkg/m.py",
        "no longer builds an httpx client: delete its entry: pkg/tests/old.py",
        "verbs/src/ no longer builds a client: drop it from the owners",
        "every listed test file must say `legitimate: <why>`",
    ]
    assert calls == [tmp_path]
