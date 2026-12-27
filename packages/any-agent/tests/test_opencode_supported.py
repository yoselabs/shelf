import json
from dataclasses import replace
from pathlib import Path
from unittest import mock

import pytest
from child_env import NotFound

from any_agent import OpenCodeDirect
from any_agent.harnesses import opencode_direct
from any_agent.harnesses import opencode_sandbox as box
from any_agent.harnesses.opencode import OpenCodeHarness, Profile
from any_agent.protocol import LaunchInputs, LaunchSpec
from any_agent.readiness import readiness

INPUTS = LaunchInputs(
    exe="/bin/oc",
    cwd="/w",
    model="m",
    effort="high",
    prompt="brief",
    system="pin",
    env={"A": "1", "SHELL": "/bin/bash", "OPENCODE_AUTH_JSON": "x", "HOME": "/h"},
    session="rid12345",
)
WRITING = replace(INPUTS, write=True)
SANDBOX_STAGES = {"sandbox", "preflight"}


def missing(name: str, *_args: object) -> object:
    raise NotFound(name, ())


def launch(
    tmp_path: Path, inputs: LaunchInputs, direct: OpenCodeDirect | None = None, profile: Profile | None = None
) -> tuple[OpenCodeHarness, LaunchSpec]:
    h = OpenCodeHarness(profile, tmp_path, env={}, direct=direct)
    return h, h.launch_spec(inputs)


def config(spec: LaunchSpec) -> dict[str, object]:
    loaded: dict[str, object] = json.loads(spec.env["OPENCODE_CONFIG_CONTENT"])
    return loaded


def table(spec: LaunchSpec) -> dict[str, object]:
    return obj(config(spec)["permission"])


def obj(found: object) -> dict[str, object]:
    assert isinstance(found, dict)
    return dict(found)


def test_supported_when_sandbox_exec_is_on_the_injected_path(tmp_path: Path) -> None:
    fake = tmp_path / "sandbox-exec"
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)
    assert OpenCodeHarness(env={"PATH": str(tmp_path)}).supported() is True


def test_unsupported_when_sandbox_exec_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("any_agent.harnesses.opencode.find", missing)
    assert OpenCodeHarness(env={}).supported() is False


def test_direct_is_supported_where_no_command_sandbox_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("any_agent.harnesses.opencode.find", missing)
    assert OpenCodeHarness(env={}, direct=OpenCodeDirect()).supported() is True


def test_a_direct_launch_writes_no_shell_wrapper_and_keeps_the_callers_shell(tmp_path: Path) -> None:
    with mock.patch.object(box, "write_shell") as shell:
        h, spec = launch(tmp_path, WRITING, OpenCodeDirect())
    shell.assert_not_called()
    assert h.shell is None
    assert list(tmp_path.glob("opencode-shell-*")) == []
    assert spec.env["SHELL"] == "/bin/bash"
    assert "sandbox-exec" not in json.dumps([spec.argv, spec.env])
    assert not {"UV_CACHE_DIR", "MISE_CACHE_DIR", "MISE_STATE_DIR", "XDG_STATE_HOME"} & set(spec.env)
    h.cleanup()


def test_a_direct_launch_keeps_the_argv_the_private_config_root_and_the_switches(tmp_path: Path) -> None:
    with mock.patch.object(box, "write_shell"):
        _h, boxed = launch(tmp_path, replace(WRITING, resume="ref"))
    _h, spec = launch(tmp_path, replace(WRITING, resume="ref"), OpenCodeDirect())
    assert spec.argv == boxed.argv
    assert spec.argv[:5] == ["/bin/oc", "run", "--pure", "--format", "json"]
    assert (spec.cwd, spec.stdin) == ("/w", "brief\npin")
    assert spec.env["XDG_CONFIG_HOME"] == str(tmp_path / "opencode-home")
    assert (tmp_path / "opencode-home").is_dir()
    assert spec.env["OPENCODE_DISABLE_PROJECT_CONFIG"] == "1"
    assert spec.env["A"] == "1"


def test_a_writing_direct_launch_allows_edit_and_bash_and_nothing_asks(tmp_path: Path) -> None:
    _h, spec = launch(tmp_path, WRITING, OpenCodeDirect())
    rules = table(spec)
    assert (rules["*"], rules["edit"], rules["bash"]) == ("allow", "allow", "allow")
    assert (rules["webfetch"], rules["websearch"], rules["task"], rules["external_directory"]) == ("deny", "deny", "deny", "deny")
    assert obj(rules["read"])["/h/.ssh"] == obj(rules["read"])[".env"] == "deny"
    assert '"ask"' not in json.dumps(rules)


def test_a_read_only_direct_launch_denies_edit_and_bash(tmp_path: Path) -> None:
    _h, spec = launch(tmp_path, INPUTS, OpenCodeDirect())
    rules = table(spec)
    assert (rules["*"], rules["edit"], rules["bash"]) == ("allow", "deny", "deny")
    assert obj(rules["read"])["*"] == "allow"
    assert obj(rules["external_directory"])["*"] == "deny"
    assert '"ask"' not in json.dumps(rules)


def test_direct_engine_only_recipes_and_read_roots_and_web_are_the_callers(tmp_path: Path) -> None:
    _h, spec = launch(tmp_path, replace(WRITING, engine_only=("release",), read_roots=("/briefs",)), OpenCodeDirect(web=True))
    rules = table(spec)
    assert obj(rules["bash"])["*"] == "allow"
    assert obj(rules["bash"])["*just release"] == "deny"
    assert rules["external_directory"] == {"*": "deny", "/briefs/**": "allow"}
    assert (rules["webfetch"], rules["websearch"]) == ("allow", "allow")
    _h, quiet = launch(tmp_path, replace(INPUTS, engine_only=("release",)), OpenCodeDirect(web=True))
    assert table(quiet)["bash"] == "deny"


def test_direct_keeps_the_provider_profile(tmp_path: Path) -> None:
    profile = Profile(providers=("opencode",), own_data=True, price="free")
    _h, spec = launch(tmp_path, WRITING, OpenCodeDirect(), profile)
    assert config(spec)["enabled_providers"] == ["opencode"]
    assert "OPENCODE_AUTH_JSON" not in spec.env
    assert spec.env["XDG_DATA_HOME"] == str(tmp_path / "opencode-free-data")
    assert Path(spec.env["XDG_CACHE_HOME"]).is_dir()


def test_direct_still_refuses_a_sealed_launch_and_a_missing_root(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no sealed launch"):
        launch(tmp_path, replace(INPUTS, sealed=True), OpenCodeDirect())
    with pytest.raises(ValueError, match="needs a `root`"):
        OpenCodeHarness(env={}, direct=OpenCodeDirect()).launch_spec(
            LaunchInputs(exe="oc", cwd="/w", model="", effort="", prompt="p", env={"HOME": "/h"})
        )


def test_without_the_opt_in_the_launch_is_the_sandboxed_one(tmp_path: Path) -> None:
    with mock.patch.object(box, "write_shell") as shell:
        h, spec = launch(tmp_path, WRITING)
    shell.assert_called_once()
    assert spec.env["SHELL"] == str(h.shell) == str(tmp_path / "opencode-shell-rid12345.sh")
    assert table(spec) == box.permissions(box.Sandbox(), write=True, home=Path("/h"))
    assert "edit" not in table(spec)


def test_the_direct_rule_does_not_promise_a_sandbox() -> None:
    assert "no sandbox" in opencode_direct.RULE
    assert opencode_direct.RULE != box.RULE


def test_direct_readiness_skips_the_sandbox_probe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    exe = tmp_path / "opencode"
    exe.write_text("#!/bin/sh\necho '1.2.3'\n")
    exe.chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "HOME": str(tmp_path)}
    monkeypatch.setattr("any_agent.readiness.preflight", lambda: "sandbox-exec could not run")
    boxed = readiness(OpenCodeHarness(env=env), env)
    direct = readiness(OpenCodeHarness(env=env, direct=OpenCodeDirect()), env)
    assert boxed.stage in SANDBOX_STAGES
    assert direct.stage not in SANDBOX_STAGES
