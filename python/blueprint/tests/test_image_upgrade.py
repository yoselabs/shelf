from __future__ import annotations

import ssl
import subprocess
from pathlib import Path

from blueprint import floor_pins, image_apply, image_registry


def test_adopted_compose_repo_plans_and_pins_conftest_preserving_locks(tmp_path: Path) -> None:
    (tmp_path / ".config/mise/locks/npm-dclint").mkdir(parents=True)
    lock = tmp_path / ".config/mise/locks/npm-dclint/linux.lock"
    lock.write_bytes(b"keep me")
    (tmp_path / ".config/mise.toml").write_text('[tools]\nnode = "24.0.0"\n')
    (tmp_path / "compose.yml").write_text("services:\n  db:\n    image: postgres:18\n")
    assert "conftest 0.71.1" in floor_pins.compose_plan(tmp_path)

    def relock(repo: Path, env: object, argv: list[str]) -> str:
        assert argv == ["mise", "lock", "conftest"]
        lock.unlink()
        return ""

    result = floor_pins.write_compose(tmp_path, {}, relock)
    assert not result.error
    assert 'conftest = "0.71.1"' in (tmp_path / ".config/mise.toml").read_text()
    assert lock.read_bytes() == b"keep me"
    assert not floor_pins.compose_plan(tmp_path)


def test_registry_uses_verified_system_bundle_and_explicit_settings(tmp_path: Path) -> None:
    bundle = next(p for p in image_registry.CA_BUNDLES if Path(p).is_file())
    context = image_registry.tls_context({"SSL_CERT_FILE": bundle})
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
    assert context.get_ca_certs()
    fallback = image_registry.tls_context({})
    assert fallback.get_ca_certs()
    assert image_registry.tls_context().get_ca_certs()


def test_plan_names_an_unpinned_syntax_line_and_is_silent_once_pinned(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, timeout=30)
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("# syntax=docker/dockerfile:1\nFROM scratch\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "Dockerfile"], check=True, timeout=30)
    assert "Dockerfile" in image_apply.plan(tmp_path)
    dockerfile.write_text(f"# syntax=docker/dockerfile:1@sha256:{'a' * 64}\nFROM scratch\n")
    assert not image_apply.plan(tmp_path)
