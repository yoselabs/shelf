"""The languages blueprint's linters read, and how a file says which one it is (ending, else the program its shebang names)."""

from __future__ import annotations

PYTHON, SHELL, NODE, UNKNOWN = "python", "shell", "node", ""
ENDINGS = {
    **dict.fromkeys((".py", ".pyi", ".pyw"), PYTHON),
    **dict.fromkeys((".sh", ".bash", ".bats", ".ksh"), SHELL),
    ".zsh": UNKNOWN,  # shellcheck reads no zsh: the ownership row names it until the owner excepts or removes it
    **dict.fromkeys((".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts"), NODE),
}
INTERPRETERS = {
    **dict.fromkeys(("python", "pypy", "uv"), PYTHON),
    **dict.fromkeys(("sh", "bash", "dash", "ksh", "bats"), SHELL),
    **dict.fromkeys(("node", "deno", "bun", "tsx", "ts-node"), NODE),
}
