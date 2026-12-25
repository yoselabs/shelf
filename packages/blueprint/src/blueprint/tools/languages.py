"""The languages blueprint's linters read, and how a file says which one it is (ending, else the program its shebang names)."""

from __future__ import annotations

PYTHON, SHELL, NODE, UNKNOWN = "python", "shell", "node", ""
ENDINGS = {
    **dict.fromkeys((".py", ".pyi", ".pyw"), PYTHON),
    **dict.fromkeys((".sh", ".bash", ".bats", ".zsh", ".ksh"), SHELL),
    **dict.fromkeys((".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts"), NODE),
}
INTERPRETERS = {
    **dict.fromkeys(("python", "pypy", "uv"), PYTHON),
    **dict.fromkeys(("sh", "bash", "dash", "zsh", "ksh", "bats"), SHELL),
    **dict.fromkeys(("node", "deno", "bun", "tsx", "ts-node"), NODE),
}
