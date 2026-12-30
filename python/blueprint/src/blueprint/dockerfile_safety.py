from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path

from blueprint import image_exceptions
from blueprint.compose_safety import build_targets
from blueprint.dockerfile_stages import stages
from blueprint.recipes.check_dockerfile_pins import logical_lines, tracked

_SECRET = re.compile(r"(?:PASSWORD|PASSWD|(?:^|_)(?:SECRET|TOKEN|API_?KEY|ACCESS_KEY|PRIVATE_KEY|CREDENTIALS?)(?:_|$))", re.IGNORECASE)


def _secret_source(source: str) -> bool:
    path = Path(source)
    name = path.name.lower()
    if name.endswith((".example", ".sample", ".template", ".pub")):
        return False
    return (
        name == ".env"
        or name.startswith((".env.", ".env*"))
        or name in {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"}
        or name.endswith((".key", ".p12", ".pfx"))
        or ("private" in name and name.endswith(".pem"))
        or ".ssh" in path.parts
    )


def _secret_instruction(text: str) -> bool:
    op, value = [*text.split(maxsplit=1), ""][:2]
    if op.upper() in {"ARG", "ENV"}:
        words = shlex.split(value)
        names = [w.split("=", 1)[0] for w in words if "=" in w] if words and "=" in words[0] else words[:1]
        return any(_SECRET.search(n) for n in names)
    if op.upper() not in {"COPY", "ADD"}:
        return False
    value = re.sub(r"^(?:--\S+\s+)+", "", value)
    sources = json.loads(value) if value.startswith("[") else shlex.split(value)
    return any(_secret_source(s) for s in sources[:-1])


def check_file(path: Path, rel: str, targets: set[str]) -> list[str]:
    found = stages(path)
    errors = []
    for stage in found:
        if stage is not found[-1] and stage.name.lower() not in {t.lower() for t in targets}:
            continue
        uid = stage.user.split(":", 1)[0]
        if not uid.isascii() or not uid.isdigit() or int(uid) == 0:
            errors.append(
                f"{rel}:{stage.user_line or stage.line} dockerfile.final_user: stage {stage.name} must end as a numbered non-root USER; "
                "set USER 1000:1000"
            )
    for line, text in logical_lines(path.read_text(encoding="utf-8")):
        if _secret_instruction(text):
            errors.append(
                f"{rel}:{line} dockerfile.secrets: secret ARG/ENV name or COPY source; use a BuildKit secret mount (--mount=type=secret)"
            )
    return errors


def findings(repo: Path, files: list[str], targets: dict[str, set[str]]) -> list[str]:
    entries = image_exceptions.overrides(repo)
    errors = []
    for rel in files:
        for error in check_file(repo / rel, rel, targets.get(rel, set())):
            where, rule, _ = error.split(" ", 2)
            path, _, number = where.rpartition(":")
            if not image_exceptions.excused(entries, rule.rstrip(":"), path, int(number)):
                errors.append(error + f"; exception: blueprint exception add override {rule.rstrip(':')} --scope {rel}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check final Dockerfile users and secret inputs without building images.")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args(argv)
    errors = findings(Path.cwd(), args.files or [p.as_posix() for p in tracked()], build_targets(Path.cwd()))
    sys.stdout.write("\n".join(errors) + "\n" if errors else "dockerfile safety: clean\n")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
