---
type: regex
target: {source: file, path: .config/blueprint/reports/stack-python-uv.md}
pattern: "\\| ✅ \\| `stack\\.python-uv\\.formatter` \\|"
---
Clean case: ruff is configured and make check runs ruff format --check, so the row is green.
