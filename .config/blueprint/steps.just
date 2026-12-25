# rendered by `blueprint gate render` sha256=1ad35b6d43170f57: never edit
# A recipe of the same name in the repo's justfile replaces these only through a declared override (gate.recipe-shadowing).
# Declared steps: each `[[tool.blueprint.gate.step]]` entry is one step, run in parallel with the standard ones.

# marker-probe: the declared command.
[group('gate')]
step-marker-probe:
    uv sync --locked --quiet --project probes/marker_probe && uv run pyrefly check -c pyproject.toml --python-interpreter-path probes/marker_probe/.venv/bin/python probes/marker_probe/run_marker.py
