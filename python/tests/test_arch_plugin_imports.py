import ast
from collections.abc import Iterator
from pathlib import Path

from any_arch import Hit, Rule, Source, plant
from blueprint.plugins import PLUGIN_DIR, load_plugins, requires_closure

_ROOT = Path(__file__).resolve().parent.parent
_PLUGINS = load_plugins(PLUGIN_DIR)
_HOME = {
    module if module.startswith("blueprint.") else f"blueprint.concerns.{module}": plugin.id
    for plugin in _PLUGINS.values()
    for module in plugin.modules
}
_BLUEPRINT_DIR = Path("blueprint/src/blueprint")
_OWNERSHIP_ROOTS = (
    "concerns",
    *(f"stacks/{path.name}/concerns" for path in sorted((_ROOT / _BLUEPRINT_DIR / "stacks").iterdir()) if path.is_dir()),
)


def _resolve(dotted: str) -> Iterator[str]:
    parts = dotted.split(".")
    for end in range(len(parts), 0, -1):
        if ".".join(parts[:end]) in _HOME:
            yield ".".join(parts[:end])
            return
    yield parts[0]


def _imported_modules(node: ast.AST) -> Iterator[str]:
    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
        if node.module == "blueprint" or node.module.startswith("blueprint."):
            base = node.module
            for alias in node.names:
                yield from _resolve(f"{base}.{alias.name}" if base else alias.name)
    elif isinstance(node, ast.Import):
        for alias in node.names:
            if alias.name.startswith("blueprint."):
                yield from _resolve(alias.name)


def _module_of(rel: str) -> str:
    return "blueprint." + ".".join(Path(rel.split("/src/blueprint/", 1)[1]).with_suffix("").parts)


def _undeclared(source: Source) -> Iterator[Hit]:
    name = _module_of(source.rel)
    mine = _HOME.get(name)
    if mine is None:
        return
    for node in (n for n in ast.walk(source.tree) if isinstance(n, ast.stmt)):
        for target in _imported_modules(node):
            theirs = _HOME.get(target)
            if theirs is not None and theirs != mine and theirs not in requires_closure(mine, _PLUGINS):
                yield f"{name}->{target}", node.lineno


_RULE = Rule(
    name="plugin imports",
    fix="a concern module imports another plugin's module only if its plugin `requires` that plugin (plugins/<id>.toml); "
    "add the requirement, or move the shared code into a plugin both require (`stacks`)",
    find=_undeclared,
    rows={},
    scope=tuple(f"{{member}}/src/blueprint/{root}/**/*.py" for root in _OWNERSHIP_ROOTS),
)


def test_every_concern_module_has_exactly_one_home_plugin() -> None:
    base = _ROOT / _BLUEPRINT_DIR
    modules = {
        "blueprint." + ".".join(p.relative_to(base).with_suffix("").parts)
        for root in _OWNERSHIP_ROOTS
        for p in (base / root).rglob("*.py")
        if p.name != "__init__.py"
    }
    owned = [m if m.startswith("blueprint.") else f"blueprint.concerns.{m}" for plugin in _PLUGINS.values() for m in plugin.modules]
    assert sorted(modules - set(owned)) == [], "a concerns module no plugin lists in `modules`"
    assert sorted({m for m in owned if owned.count(m) > 1}) == [], "a concerns module two plugins list"
    assert sorted(set(owned) - modules) == [], "a plugin lists a module that does not exist"


def test_the_rule_sees_a_planted_undeclared_import(tmp_path: Path) -> None:
    found = plant(
        _RULE, tmp_path, "from blueprint.concerns.beads import backlog\n", path="packages/blueprint/src/blueprint/concerns/agents/agents.py"
    )
    assert list(found) == ["blueprint.concerns.agents.agents->blueprint.concerns.beads.backlog"]
