from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_SPEC = (
    '[[service]]\nname = "api"\ncwd = "backend"\ncommand = ["server", "--fd", "{fd}"]\nready = "/healthz"\n\n'
    '[[service]]\nname = "web"\ncwd = "ui"\ncommand = ["pnpm", "exec", "vite", "--host", "127.0.0.1", "--port", "{port}"]\n'
    'needs = ["api"]\nprimary = true\n'
)
_PORT, _PROXY, _LOOPBACK, _STATE, _DECLARED = (
    "dev.no-fixed-port",
    "dev.proxy-from-env",
    "dev.loopback-only",
    "dev.state-ignored",
    "dev.session-declared",
)
_UNPROVEN = "unproven-standard: "


def _row(repo: Repo, row_id: str) -> tuple[Verdict, str]:
    row = next(r for r in run(repo.root, concern="dev", env=repo.env).rows if r.id == row_id)
    return row.verdict, row.evidence


def _vite(repo: Repo, config: str = "export default {};\n") -> None:
    repo.write("ui/vite.config.ts", config)


def test_a_literal_server_port_in_a_vite_config_fails_naming_file_and_line(repo: Repo) -> None:
    _vite(repo, "import { defineConfig } from 'vite';\nexport default defineConfig({\n  server: { port: 5173 },\n});\n")
    verdict, evidence = _row(repo, _PORT)
    assert verdict is Verdict.FAILING
    assert "ui/vite.config.ts:3" in evidence
    assert evidence.startswith(_UNPROVEN)


def test_a_hmr_port_and_a_literal_proxy_target_fail_too(repo: Repo) -> None:
    _vite(
        repo,
        "export default {\n  server: {\n    hmr: { port: 24678 },\n    proxy: { '/api': { target: 'http://127.0.0.1:8000' } },\n  },\n};\n",
    )
    verdict, evidence = _row(repo, _PORT)
    assert verdict is Verdict.FAILING
    assert "ui/vite.config.ts:3" in evidence
    assert "ui/vite.config.ts:4" in evidence


def test_the_word_localhost_in_a_dev_surface_fails(repo: Repo) -> None:
    _vite(repo, "export default {\n  server: { proxy: { '/api': 'http://localhost' } },\n};\n")
    verdict, evidence = _row(repo, _PORT)
    assert verdict is Verdict.FAILING
    assert "ui/vite.config.ts:2" in evidence


def test_a_port_the_session_hands_over_passes(repo: Repo) -> None:
    _vite(repo, "export default {\n  server: { host: '127.0.0.1', strictPort: true },\n};\n")
    repo.write(".config/dev.toml", _SPEC)
    assert _row(repo, _PORT)[0] is Verdict.PASSING


@pytest.mark.parametrize(
    "command",
    ['"--port", "5173"', '"--port=5173"', '"--port", "5173", "--strictPort"'],
)
def test_a_literal_port_in_a_service_command_fails_naming_the_spec_line(repo: Repo, command: str) -> None:
    repo.write(".config/dev.toml", f'[[service]]\nname = "web"\ncommand = ["vite", {command}]\n')
    verdict, evidence = _row(repo, _PORT)
    assert verdict is Verdict.FAILING
    assert ".config/dev.toml:3" in evidence


def test_a_literal_port_in_a_dev_recipe_fails_and_in_another_recipe_does_not(repo: Repo) -> None:
    repo.write("justfile", "serve:\n    python -m http.server --port 8000\n\ndev:\n    pnpm exec vite --port 5173\n")
    _vite(repo)
    verdict, evidence = _row(repo, _PORT)
    assert verdict is Verdict.FAILING
    assert "justfile:5" in evidence
    assert "justfile:2" not in evidence


def test_a_literal_port_in_a_dev_script_of_package_json_fails(repo: Repo) -> None:
    repo.write("ui/package.json", '{\n  "scripts": {\n    "build": "vite build --port 1",\n    "dev": "vite --port 5173"\n  }\n}\n')
    _vite(repo)
    verdict, evidence = _row(repo, _PORT)
    assert verdict is Verdict.FAILING
    assert "ui/package.json:4" in evidence
    assert "ui/package.json:3" not in evidence


def test_a_loopback_url_with_a_literal_port_in_frontend_source_fails_but_its_tests_do_not(repo: Repo) -> None:
    _vite(repo)
    repo.write("ui/src/api.ts", "export const base = 'http://localhost:8000';\n")
    repo.write("ui/src/api.test.ts", "const mock = 'http://localhost:8000';\n")
    repo.write("ui/src/relative.ts", "export const base = '/api';\n")
    verdict, evidence = _row(repo, _PORT)
    assert verdict is Verdict.FAILING
    assert "ui/src/api.ts:1" in evidence
    assert "api.test.ts" not in evidence
    assert "relative.ts" not in evidence


def test_a_shipped_default_port_in_python_is_product_behaviour_and_passes(repo: Repo) -> None:
    repo.write("backend/serve/cli.py", "DEFAULT_PORT = 47800\n")
    repo.write(".config/dev.toml", _SPEC)
    _vite(repo)
    assert _row(repo, _PORT)[0] is Verdict.PASSING


def test_a_repo_with_no_dev_surface_is_not_applicable_to_the_four_judging_rows(repo: Repo) -> None:
    repo.write("README.md", "x\n")
    for row_id in (_PORT, _PROXY, _LOOPBACK, _STATE):
        assert _row(repo, row_id)[0] is Verdict.NOT_APPLICABLE, row_id


def test_a_scoped_override_excuses_one_file(repo: Repo) -> None:
    _vite(repo, "export default { server: { port: 5173 } };\n")
    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "dev.no-fixed-port"\nscope = "ui/vite.config.ts"\nreason = "the preview port is a product fact"\n'
        "expires = 2099-01-01\n",
    )
    assert _row(repo, _PORT)[0] is not Verdict.FAILING


def test_a_proxy_target_taken_from_the_session_environment_passes(repo: Repo) -> None:
    _vite(repo, "export default {\n  server: { proxy: { '/api': { target: process.env.DEV_API_URL } } },\n};\n")
    assert _row(repo, _PROXY)[0] is Verdict.PASSING


def test_a_literal_proxy_target_fails_the_proxy_row_and_names_the_line(repo: Repo) -> None:
    _vite(repo, "export default {\n  server: {\n    proxy: {\n      '/api': { target: 'http://127.0.0.1:8000' },\n    },\n  },\n};\n")
    verdict, evidence = _row(repo, _PROXY)
    assert verdict is Verdict.FAILING
    assert "ui/vite.config.ts:4" in evidence
    assert "DEV_" in evidence


def test_a_vite_config_without_a_proxy_is_not_applicable_to_the_proxy_row(repo: Repo) -> None:
    _vite(repo)
    assert _row(repo, _PROXY)[0] is Verdict.NOT_APPLICABLE


@pytest.mark.parametrize(
    ("config", "line"),
    [
        ("export default {\n  server: { host: true },\n};\n", 2),
        ("export default {\n  server: { host: '0.0.0.0' },\n};\n", 2),
    ],
)
def test_a_vite_server_listening_beyond_loopback_fails(repo: Repo, config: str, line: int) -> None:
    _vite(repo, config)
    verdict, evidence = _row(repo, _LOOPBACK)
    assert verdict is Verdict.FAILING
    assert f"ui/vite.config.ts:{line}" in evidence


@pytest.mark.parametrize("command", ['"--host", "0.0.0.0"', '"--host"', '"--host", "--strictPort"', '"--host=0.0.0.0"'])
def test_a_service_command_listening_beyond_loopback_fails(repo: Repo, command: str) -> None:
    repo.write(".config/dev.toml", f'[[service]]\nname = "web"\ncommand = ["vite", {command}]\n')
    verdict, evidence = _row(repo, _LOOPBACK)
    assert verdict is Verdict.FAILING
    assert ".config/dev.toml:3" in evidence


def test_a_bare_host_flag_in_a_dev_script_fails_and_a_loopback_host_passes(repo: Repo) -> None:
    repo.write("ui/package.json", '{\n  "scripts": {\n    "dev": "vite --host"\n  }\n}\n')
    _vite(repo)
    assert _row(repo, _LOOPBACK)[0] is Verdict.FAILING
    repo.write("ui/package.json", '{\n  "scripts": {\n    "dev": "vite --host 127.0.0.1"\n  }\n}\n')
    assert _row(repo, _LOOPBACK)[0] is Verdict.PASSING


def test_the_session_state_folder_must_be_git_ignored(repo: Repo) -> None:
    repo.write(".config/dev.toml", _SPEC)
    verdict, evidence = _row(repo, _STATE)
    assert verdict is Verdict.FAILING
    assert ".cache/dev/" in evidence
    repo.write(".gitignore", ".cache/\n")
    assert _row(repo, _STATE)[0] is Verdict.PASSING


def _python_and_vite(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("ui/package.json", '{"name":"ui","devDependencies":{"vite":"8"}}')
    repo.write("ui/pnpm-lock.yaml", "")
    _vite(repo)


_ANY_DEV = (
    '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n\n[dependency-groups]\ndev = ["any-dev"]\n\n'
    '[tool.uv.sources]\nany-dev = { git = "https://github.com/yoselabs/shelf", subdirectory = "packages/any-dev", '
    'tag = "blueprint-v0.44.5" }\n'
)


def test_a_python_module_with_a_vite_module_and_no_session_spec_fails_with_a_draft(repo: Repo) -> None:
    _python_and_vite(repo)
    verdict, evidence = _row(repo, _DECLARED)
    assert verdict is Verdict.FAILING
    assert ".config/dev.toml" in evidence
    assert evidence.startswith(_UNPROVEN)
    row = next(r for r in run(repo.root, concern="dev", env=repo.env).rows if r.id == _DECLARED)
    assert 'cwd = "backend"' in row.remediation
    assert 'cwd = "ui"' in row.remediation
    assert "{port}" in row.remediation
    assert "any-dev" in row.remediation


def test_a_spec_with_a_service_per_module_and_the_dependency_passes(repo: Repo) -> None:
    _python_and_vite(repo)
    repo.write("backend/pyproject.toml", _ANY_DEV)
    repo.write(".config/dev.toml", _SPEC)
    assert _row(repo, _DECLARED)[0] is Verdict.PASSING


def test_a_missing_dependency_fails_naming_it(repo: Repo) -> None:
    _python_and_vite(repo)
    repo.write(".config/dev.toml", _SPEC)
    verdict, evidence = _row(repo, _DECLARED)
    assert verdict is Verdict.FAILING
    assert "any-dev" in evidence
    assert "backend/pyproject.toml" in evidence


def test_a_spec_with_no_service_for_the_node_module_fails_naming_it(repo: Repo) -> None:
    _python_and_vite(repo)
    repo.write("backend/pyproject.toml", _ANY_DEV)
    repo.write(".config/dev.toml", '[[service]]\nname = "api"\ncwd = "backend"\ncommand = ["server", "--fd", "{fd}"]\nready = "/h"\n')
    verdict, evidence = _row(repo, _DECLARED)
    assert verdict is Verdict.FAILING
    assert "ui" in evidence


def test_a_repo_without_both_a_python_and_a_vite_module_is_not_applicable_to_the_declared_row(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    assert _row(repo, _DECLARED)[0] is Verdict.NOT_APPLICABLE


@pytest.mark.parametrize("row_id", [_DECLARED, _PORT, _PROXY, _LOOPBACK, _STATE])
def test_a_library_with_python_and_vite_needs_no_server_session(repo: Repo, row_id: str) -> None:
    _python_and_vite(repo)
    repo.write(".config/blueprint.toml", '[profile]\nkind = "library"\n')
    _vite(repo, "export default { server: { host: true, port: 5173, proxy: { '/api': { target: 'http://localhost:8000' } } } };\n")
    assert _row(repo, row_id)[0] is Verdict.NOT_APPLICABLE
