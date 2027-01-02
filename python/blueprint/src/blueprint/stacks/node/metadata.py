from pathlib import Path

LAYOUT_MODULE = "blueprint.stacks.node.concerns.node_layout"
PROXY_MODULE = "blueprint.stacks.node.concerns.proxy_env"
COVERAGE_FIX = "blueprint.stacks.node.fixes.c8_coverage:c8_for_a_test_script"
COVERAGE_ROWS = ("stack.node.coverage",)
TEMPLATES = Path(__file__).with_name("just")
