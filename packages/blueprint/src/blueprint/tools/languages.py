from __future__ import annotations

PYTHON, SHELL, NODE, UNKNOWN = "python", "shell", "node", ""
ENDINGS = {
    **dict.fromkeys((".py", ".pyi", ".pyw"), PYTHON),
    **dict.fromkeys((".sh", ".bash", ".bats", ".ksh"), SHELL),
    ".zsh": UNKNOWN,
    **dict.fromkeys((".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts"), NODE),
}
INTERPRETERS = {
    **dict.fromkeys(("python", "pypy", "uv"), PYTHON),
    **dict.fromkeys(("sh", "bash", "dash", "ksh", "bats"), SHELL),
    **dict.fromkeys(("node", "deno", "bun", "tsx", "ts-node"), NODE),
}
