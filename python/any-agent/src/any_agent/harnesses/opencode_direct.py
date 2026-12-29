from pathlib import Path

from any_agent._json import Json, record
from any_agent.harnesses import opencode_sandbox as box
from any_agent.harnesses.opencode_sandbox import Sandbox
from any_agent.protocol import LaunchInputs

RULE = (
    "You run unattended, directly on this machine: no sandbox confines your commands. A tool call the permission rules refuse "
    "stays refused: do not work around it; say which call and why in your final message, and go on without it."
)


@record
class OpenCodeDirect:
    web: bool = False


def make_roots(env: dict[str, str], root: Path, *, own_data: bool) -> None:
    roots = [Path(env["XDG_CONFIG_HOME"])]
    if own_data:
        env["XDG_DATA_HOME"], env["XDG_CACHE_HOME"] = str(root / "opencode-free-data"), str(root / "opencode-free-cache")
        roots += [Path(env["XDG_DATA_HOME"]), Path(env["XDG_CACHE_HOME"])]
    for r in roots:
        r.mkdir(parents=True, exist_ok=True)


def permissions(direct: OpenCodeDirect, sandbox: Sandbox, i: LaunchInputs) -> dict[str, Json]:
    table = box.permissions(sandbox, i.write, i.engine_only, i.read_roots, home=box.home_of(i.env))
    bash: Json = {"*": "allow", **box.engine_only_rules(sandbox, i.engine_only)} if i.engine_only else "allow"
    web = "allow" if direct.web else "deny"
    return table | {"bash": bash if i.write else "deny", "edit": "allow" if i.write else "deny", "webfetch": web, "websearch": web}
